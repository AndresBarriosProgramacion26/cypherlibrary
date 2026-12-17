"""Windowless LIV launcher for Windows (no black terminal, ever).

The desktop shortcut runs the bundled ``pythonw.exe`` on a tiny
``liv_launcher.pyw`` bootstrap that calls :func:`main` here. The
happy path shows no console at all: the reader starts, the launcher
waits until it actually answers HTTP, and only then opens the LIV
in its own application window (Edge app mode: no address bar, no
tabs, its own taskbar entry, titled by the reader page itself,
"LIV — Biblioteca"). A second click finds the already-running
reader and opens a fresh app window onto it (Edge may instead
focus the window already open for the same profile; either way no
second server starts). Only when Edge is absent or fails to start
does the launcher fall back to the default browser, and it records
that fallback in the log — the browser is the exception, never
the product.

Every failure is visible in Portuguese: exceptions are appended to
``liv-erro.log`` in the shelf directory (with traceback and
timestamp) and shown in a Windows message box naming that log.
Nothing exits silently, and nothing waits forever in a black
window — the failure shape the first real Windows user hit when
the shortcut ran a ``.cmd`` console launcher.

Standard library only, like the rest of the app. The logic is
platform-neutral and unit-tested on Linux with injected browser /
message-box / server factories; only the message box itself is
Windows-specific (ctypes ``MessageBoxW``), with a printed fallback.
"""

from __future__ import annotations

import json
import os
import sys
import time
import subprocess
import traceback
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

DEFAULT_PORT = 8789
# Ports probed for an already-running reader / tried for a fresh
# one, in order. The default first, then neighbours, then the OS
# picks an ephemeral port (0) as the last resort.
PORT_CANDIDATES = tuple(range(DEFAULT_PORT, DEFAULT_PORT + 10))
STATE_NAME = "liv-reader.json"
LOG_NAME = "liv.log"
ERROR_LOG_NAME = "liv-erro.log"
# The app window's own Edge profile, inside the shelf folder: it
# never mixes with the person's everyday Edge profile (history,
# extensions, signed-in accounts stay out of the LIV), and a
# dedicated profile is what makes Edge treat the window as its
# own application instead of another tab. It is disposable cache,
# not shelf data: deleting it loses only window state.
APP_PROFILE_NAME = "liv-janela"
# Where Edge lives on a stock Windows install, relative to the
# Program Files roots. Both roots are probed: 64-bit Edge usually
# sits under "Program Files (x86)" for historical reasons.
_EDGE_RELATIVE = r"Microsoft\Edge\Application\msedge.exe"
# The reader's home page always names the project; a random local
# server squatting on a candidate port does not.
_READER_MARKER = "CypherLibrary"


def shelf_dir(env: dict | None = None) -> Path:
    """Where the shelf lives: explicit override, else per-user."""
    env = os.environ if env is None else env
    explicit = env.get("CYPHERLIBRARY_DATA")
    if explicit:
        return Path(explicit)
    local = env.get("LOCALAPPDATA")
    if local:
        return Path(local) / "CypherLibrary"
    return Path.home() / ".cypherlibrary"


def _stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _append_log(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        pass  # logging must never become the failure


def message_box(title: str, text: str) -> None:
    """Show a Windows message box; print where there is none."""
    try:
        import ctypes

        windll = getattr(ctypes, "windll", None)
        if windll is not None:
            # MB_OK | MB_ICONERROR | MB_SETFOREGROUND
            windll.user32.MessageBoxW(None, text, title,
                                      0x00000010 | 0x00010000)
            return
    except Exception:
        pass
    print(f"{title}\n{text}", file=sys.stderr)


def _redirect_streams(shelf: Path) -> None:
    """pythonw has no console: sys.stdout/stderr are None there.

    Any stray print in the app would crash on None, so point both
    at the shelf log before doing anything else.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        shelf.mkdir(parents=True, exist_ok=True)
        stream = (shelf / LOG_NAME).open("a", encoding="utf-8",
                                         buffering=1)
    except OSError:
        import io

        stream = io.StringIO()
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def probe_reader(url: str, timeout: float = 1.5) -> bool:
    """True when ``url`` answers like the LIV reader home page."""
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "liv-launcher"})
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            body = resp.read(65536).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError):
        return False
    return _READER_MARKER in body


def find_running_reader(shelf: Path, probe=probe_reader,
                        ports=PORT_CANDIDATES) -> str | None:
    """URL of an already-running reader for this shelf, if any.

    The state file written at startup names the exact port; the
    candidate scan covers a reader started by hand (``read`` CLI).
    Either way the answer must prove itself over HTTP — a stale
    state file or a foreign server never counts.
    """
    state = shelf / STATE_NAME
    try:
        data = json.loads(state.read_text(encoding="utf-8"))
        url = str(data.get("url", ""))
        if url.startswith("http://127.0.0.1:") and probe(url):
            return url
    except (OSError, ValueError, AttributeError):
        pass
    for port in ports:
        url = f"http://127.0.0.1:{port}/"
        if probe(url, timeout=0.4):
            return url
    return None


def _wait_ready(url: str, probe=probe_reader,
                timeout: float = 30.0, sleep=time.sleep) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if probe(url, timeout=1.0):
            return True
        sleep(0.2)
    return probe(url, timeout=1.0)


def find_edge(env: dict | None = None, exists=None) -> str | None:
    """Path of ``msedge.exe`` on this machine, or None.

    Probes the two standard install roots (from the environment
    Windows itself sets, with the stock ``C:`` locations as
    defaults when a variable is missing). ``exists`` is injectable
    so tests can stage a machine with or without Edge.
    """
    env = os.environ if env is None else env
    exists = os.path.isfile if exists is None else exists
    roots = [
        env.get("ProgramFiles(x86)") or r"C:\Program Files (x86)",
        env.get("ProgramFiles") or r"C:\Program Files",
    ]
    for root in roots:
        candidate = root.rstrip("\\/") + "\\" + _EDGE_RELATIVE
        if exists(candidate):
            return candidate
    return None


def edge_app_command(edge: str, url: str, shelf: Path) -> list[str]:
    """The argv that opens the reader as its own app window.

    ``--app`` is the whole point: a standalone window with no
    address bar, tabs, or favourites — the LIV as software, not
    as a website. ``--user-data-dir`` gives that window a profile
    of its own inside the shelf folder. No ``--app-id``: that flag
    names an already-installed web app, and inventing an id here
    would claim an installation that never happened; the window
    takes its title and icon from the reader page (its ``<title>``
    and favicon), which is the honest identity available.
    """
    return [
        edge,
        f"--app={url}",
        f"--user-data-dir={shelf / APP_PROFILE_NAME}",
        "--no-first-run",
        "--no-default-browser-check",
    ]


def _open_app_window(url: str, opener, shelf: Path, show, *,
                     env: dict | None = None, exists=None,
                     spawn=None, startfile=None) -> None:
    """Open the LIV window; fall back to the browser only on failure.

    Edge app mode is the product surface. The default browser is
    reached only when Edge is not installed or refuses to start,
    and that fallback is written to the log so a report of "it
    opened in my browser" is diagnosable after the fact. If even
    the browser cannot be opened, ``_open_browser`` shows the
    Portuguese box with the address — never silence.
    """
    spawn = subprocess.Popen if spawn is None else spawn
    edge = find_edge(env, exists=exists)
    if edge is not None:
        try:
            spawn(edge_app_command(edge, url, shelf))
        except Exception as exc:  # noqa: BLE001 - fall back, logged
            _append_log(
                shelf / LOG_NAME,
                f"[{_stamp()}] Não consegui abrir a janela do LIV "
                f"({edge}: {exc!r}); abrindo no navegador padrão "
                "como reserva.\n")
        else:
            _append_log(
                shelf / LOG_NAME,
                f"[{_stamp()}] Janela do LIV aberta ({edge} "
                f"--app={url}).\n")
            return
    else:
        _append_log(
            shelf / LOG_NAME,
            f"[{_stamp()}] Edge não encontrado nesta máquina; "
            "abrindo no navegador padrão como reserva.\n")
    _open_browser(url, opener, shelf, show, startfile=startfile)


def _open_browser(url: str, opener, shelf: Path, show,
                  startfile=None) -> None:
    """Open the default browser, reliably, on Windows first.

    Evidence from the first real Windows machine: the reader
    server started fine ("Reader at http://127.0.0.1:8789") but
    the browser never appeared — ``webbrowser.open`` under the
    embeddable Python / .cmd launch silently did nothing, leaving
    a black terminal as the only visible result. So on Windows
    the primary path is ``os.startfile(url)``, which hands the
    URL to the shell's registered browser directly; webbrowser is
    the fallback, and if both fail the user gets a Portuguese box
    with the address to type — never silence.
    """
    opened = False
    startfile = getattr(os, "startfile", None) \
        if startfile is None else startfile
    if startfile is not None:
        try:
            startfile(url)
            opened = True
        except Exception:
            opened = False
    if not opened:
        try:
            opened = opener(url) is not False
        except Exception:
            opened = False
    if not opened:
        show(
            "LIV — Biblioteca",
            "O LIV está rodando, mas não consegui abrir a janela "
            "dele nem o seu navegador automaticamente.\n\n"
            f"Abra o navegador e digite este endereço:\n{url}\n\n"
            f"(Detalhes em {shelf / LOG_NAME})",
        )


def _fail(shelf: Path, exc: BaseException, show) -> int:
    log = shelf / ERROR_LOG_NAME
    _append_log(
        log,
        f"\n[{_stamp()}] O LIV não conseguiu iniciar.\n"
        + "".join(traceback.format_exception(exc)),
    )
    show(
        "LIV — Biblioteca",
        "O LIV não conseguiu iniciar.\n\n"
        f"O erro foi registrado em:\n{log}\n\n"
        "Tente abrir de novo. Se continuar, envie esse arquivo "
        "para quem te passou o LIV — ele diz exatamente o que "
        "aconteceu.",
    )
    return 1


def main(argv: list[str] | None = None, *,
         env: dict | None = None,
         opener=None, show=None, probe=probe_reader,
         server_factory=None, node_factory=None,
         exists=None, spawn=None, startfile=None,
         ports=PORT_CANDIDATES,
         serve_forever: bool = True) -> int:
    """Launch the reader windowlessly; never raise, never hang mute.

    Returns 0 when the app window (or, only as a logged fallback,
    the browser) was pointed at a live reader (new
    or already running) and, with ``serve_forever``, after the
    reader stops. Returns 1 after showing the Portuguese error
    box. Dependencies are injectable for tests.
    """
    opener = webbrowser.open if opener is None else opener
    show = message_box if show is None else show
    shelf = shelf_dir(env)
    _redirect_streams(shelf)
    try:
        shelf.mkdir(parents=True, exist_ok=True)
        _append_log(shelf / LOG_NAME,
                    f"[{_stamp()}] LIV iniciando (prateleira: "
                    f"{shelf})\n")
        running = find_running_reader(shelf, probe=probe,
                                      ports=ports)
        if running:
            _append_log(shelf / LOG_NAME,
                        f"[{_stamp()}] Leitor já estava rodando "
                        f"em {running}; abrindo a janela do LIV.\n")
            print(f"O LIV já está rodando em {running} — "
                  "abrindo a janela do LIV.", flush=True)
            _open_app_window(running, opener, shelf, show, env=env,
                             exists=exists, spawn=spawn,
                             startfile=startfile)
            return 0

        if node_factory is None:
            from .node import Node

            node_factory = lambda: Node(path=shelf)  # noqa: E731
        if server_factory is None:
            from .reader import make_reader_server

            server_factory = make_reader_server
        node = node_factory()

        server = None
        last_error: OSError | None = None
        for port in (*ports, 0):
            try:
                server = server_factory(node, "127.0.0.1", port,
                                        data_dir=str(shelf))
                break
            except OSError as exc:  # port busy: try the next
                last_error = exc
                continue
        if server is None:
            raise last_error or OSError("nenhuma porta livre")
        bound_port = server.server_address[1]
        url = f"http://127.0.0.1:{bound_port}/"

        import threading

        thread = threading.Thread(target=server.serve_forever,
                                  daemon=True)
        thread.start()
        if not _wait_ready(url, probe=probe):
            server.shutdown()
            server.server_close()
            raise RuntimeError(
                f"o leitor não respondeu em {url} após iniciar")
        _append_log(shelf / LOG_NAME,
                    f"[{_stamp()}] Leitor respondendo em {url}\n")
        try:
            (shelf / STATE_NAME).write_text(
                json.dumps({"url": url, "port": bound_port,
                            "pid": os.getpid()}),
                encoding="utf-8")
        except OSError:
            pass  # single-instance aid, never a launch gate
        print(f"LIV rodando em {url} — a janela do LIV abriu. "
              "Feche esta janela para parar o LIV.",
              flush=True)
        _open_app_window(url, opener, shelf, show, env=env,
                         exists=exists, spawn=spawn,
                         startfile=startfile)
        if not serve_forever:
            return 0
        try:
            thread.join()
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
            server.server_close()
            try:
                (shelf / STATE_NAME).unlink()
            except OSError:
                pass
        return 0
    except BaseException as exc:  # noqa: BLE001 - visible or nothing
        if isinstance(exc, KeyboardInterrupt):
            return 0
        return _fail(shelf, exc, show)


if __name__ == "__main__":
    raise SystemExit(main())
