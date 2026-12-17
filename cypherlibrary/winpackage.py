"""Deterministic, unsigned native package for Windows.

The Windows counterpart of the Debian-style package in
``debpackage.py`` and the macOS bundle in ``macospackage.py``: a
``CypherLibrary`` folder delivered as a ``.zip``, constructed in
pure standard-library Python — sorted entries, zip-epoch timestamps,
fixed compression and modes — so the same tree (plus the pinned
interpreter below) always builds byte-identical output and anyone
can rebuild and compare SHA-256, exactly as with the other packages.

The folder holds that same single-file app (byte-identical to
``scripts/build_zipapp.py``), a ``CypherLibrary.cmd`` launcher to
double-click, a ``manifest.json`` recording the version and the
app's SHA-256, the license, a ``README-FIRST.txt``, and — since the
first real Windows user had no Python installed and the package
refused to start — the official Python embeddable distribution for
Windows amd64 under ``python\\``, so double-click works on a machine
with no Python at all. The embeddable zip is pinned by version, URL
and SHA-256 below; the builder fetches it from python.org (cached
outside the repo) or takes ``CYPHERLIBRARY_PYTHON_EMBED_ZIP`` /
an explicit path, and refuses loudly on any hash mismatch. Its
``python312._pth`` is rewritten to also put ``..\\cypherlibrary.pyz``
on ``sys.path``, so the app archive is importable however the
interpreter treats the script argument under ``._pth`` isolation;
the PSF license ships inside ``python\\LICENSE.txt``. The launcher
prefers the bundled interpreter, falls back to a system Python
3.10+ (``py`` launcher, then ``python``, each proven by running the
version check, which rejects the Microsoft Store stub), and opens
the reader on a per-user shelf under
``%LOCALAPPDATA%\\CypherLibrary`` (``CYPHERLIBRARY_DATA`` overrides
the shelf, ``CYPHERLIBRARY_PYTHON`` the interpreter). Launcher
messages are Portuguese first, English second: the site audience
is Brazilian and non-technical.

Honest limits: the package is **unsigned** — Windows SmartScreen
may warn about an unrecognized app on first launch, and signing
(and the certificate it needs) is optional post-v1.0 polish, not
a gate. The bundled interpreter is amd64-only and adds roughly
11 MB to the download. There is no auto-update: a new version is
a new download, and the shelf survives replacing the folder
because it lives outside it. Verification below proves structure
and integrity against the package's own recorded hashes and an
optional checksum file; it does not prove who built the package,
and it installs or extracts nothing.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .debpackage import DebError, _build_pyz_bytes
from .macospackage import MacOSPackageError, _check_pyz
from .macospackage import _read_package_version as _macos_version
from .release import _read_regular_capped

MAX_PACKAGE_BYTES = 64 * 1024 * 1024
MAX_MEMBER_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 128
MAX_CHECKSUM_BYTES = 4096
MAX_PROBLEMS = 100

MANIFEST_FORMAT = "cypherlibrary-windows-package/2"

# The bundled interpreter: official Python embeddable distribution
# for Windows amd64, pinned. The builder downloads exactly this
# file and refuses any other bytes; bump all three together.
EMBED_PYTHON_VERSION = "3.12.10"
EMBED_PYTHON_FILENAME = f"python-{EMBED_PYTHON_VERSION}-embed-amd64.zip"
EMBED_PYTHON_URL = (
    f"https://www.python.org/ftp/python/{EMBED_PYTHON_VERSION}/"
    f"{EMBED_PYTHON_FILENAME}"
)
EMBED_PYTHON_SHA256 = (
    "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
)
EMBED_CACHE_ENV = "CYPHERLIBRARY_EMBED_CACHE"
EMBED_ZIP_ENV = "CYPHERLIBRARY_PYTHON_EMBED_ZIP"
MAX_EMBED_BYTES = 32 * 1024 * 1024
_FOLDER = "CypherLibrary"
LAUNCHER_PATH = f"{_FOLDER}/CypherLibrary.cmd"
WINDOWLESS_LAUNCHER_PATH = f"{_FOLDER}/liv_launcher.pyw"
MANIFEST_PATH = f"{_FOLDER}/manifest.json"
PYZ_PATH = f"{_FOLDER}/cypherlibrary.pyz"
README_PATH = f"{_FOLDER}/README-FIRST.txt"
LICENSE_PATH = f"{_FOLDER}/LICENSE"
PYTHON_DIR = f"{_FOLDER}/python"
PYTHON_EXE_PATH = f"{PYTHON_DIR}/python.exe"
PYTHON_LICENSE_PATH = f"{PYTHON_DIR}/LICENSE.txt"
PYTHON_PTH_PATH = f"{PYTHON_DIR}/python312._pth"

# Entries the embeddable zip must carry for the app to run: the
# interpreter, its DLLs, the zipped standard library (ssl, hashlib,
# socket, decimal, unicodedata, xml and friends live there or in
# the .pyd files beside it), and the PSF license. The app's imports
# were audited against this set; tkinter/idle/pip/venv are absent
# from the embeddable build and unused by the app.
_REQUIRED_EMBED_ENTRIES = {
    "LICENSE.txt", "libcrypto-3.dll", "libffi-8.dll",
    "libssl-3.dll", "pyexpat.pyd", "python.exe", "python3.dll",
    "python312._pth", "python312.dll", "python312.zip",
    "pythonw.exe", "select.pyd", "unicodedata.pyd",
    "vcruntime140.dll", "vcruntime140_1.dll", "_bz2.pyd",
    "_ctypes.pyd", "_decimal.pyd", "_elementtree.pyd",
    "_hashlib.pyd", "_lzma.pyd", "_multiprocessing.pyd",
    "_overlapped.pyd", "_queue.pyd", "_socket.pyd", "_ssl.pyd",
}
# Rewritten ._pth: stdlib zip, the interpreter's own folder (where
# the .pyd/DLL files sit), and the app archive in the parent
# folder, so cypherlibrary.pyz is on sys.path even under ._pth
# isolation. No "import site": nothing is pip-installed, ever.
_PTH_CONTENT = "python312.zip\r\n.\r\n..\\cypherlibrary.pyz\r\n"

_ZIP_DATE = (1980, 1, 1, 0, 0, 0)
_VERSION_RE = re.compile(r"^[0-9][A-Za-z0-9.+~-]*$")
_CHECKSUM_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9_.+-]+)$")

# Batch files need CRLF line endings for labels to parse reliably on
# every Windows version, so the launcher template is stored with
# "\\r\\n" joins and verified byte for byte in that form.
_LAUNCHER_LINES = [
    "@echo off",
    "chcp 65001 >nul",
    "setlocal EnableExtensions DisableDelayedExpansion",
    "rem CypherLibrary (LIV): abre o leitor local na sua prateleira,",
    "rem criando-a no primeiro uso. Este pacote traz o Python",
    "rem embutido na pasta python, entao nao precisa instalar nada.",
    "rem Mantenha esta janela aberta enquanto le; fecha-la para o",
    "rem leitor local. CYPHERLIBRARY_DATA muda onde a prateleira",
    "rem fica (padrao %LOCALAPPDATA%\\CypherLibrary) e",
    "rem CYPHERLIBRARY_PYTHON escolhe outro interpretador.",
    "",
    'set "APP=%~dp0liv_launcher.pyw"',
    'if not exist "%APP%" goto :missing_app',
    "",
    'set "SHELF="',
    'if defined CYPHERLIBRARY_DATA set "SHELF=%CYPHERLIBRARY_DATA%"',
    'if not defined SHELF if defined LOCALAPPDATA '
    'set "SHELF=%LOCALAPPDATA%\\CypherLibrary"',
    "if not defined SHELF goto :no_home",
    'set "CYPHERLIBRARY_DATA=%SHELF%"',
    "",
    "rem Interpretador, nesta ordem: o escolhido explicitamente, o",
    "rem Python embutido do pacote, e por fim um Python 3.10+ do",
    "rem sistema (lancador py, depois python). Cada candidato prova",
    "rem a versao executando de fato, o que rejeita o atalho da",
    "rem Microsoft Store chamado python, que nao roda codigo nenhum.",
    'set "PY="',
    "if defined CYPHERLIBRARY_PYTHON goto :explicit_python",
    'if not exist "%~dp0python\\python.exe" goto :system_python',
    '"%~dp0python\\python.exe" -c "import sys; '
    'sys.exit(0 if sys.version_info >= (3, 10) else 1)" '
    ">nul 2>&1",
    "if errorlevel 1 goto :system_python",
    'set "PY=%~dp0python\\python.exe"',
    "goto :run_bundled",
    "",
    ":system_python",
    'py -3 -c "import sys; '
    'sys.exit(0 if sys.version_info >= (3, 10) else 1)" '
    '>nul 2>&1 && set "PY=py -3"',
    "if defined PY goto :run",
    'python -c "import sys; '
    'sys.exit(0 if sys.version_info >= (3, 10) else 1)" '
    '>nul 2>&1 && set "PY=python"',
    "if defined PY goto :run",
    "goto :no_python",
    "",
    ":explicit_python",
    "rem Uma escolha explicita e honrada ou relatada, nunca trocada",
    "rem em silencio por outro interpretador.",
    '"%CYPHERLIBRARY_PYTHON%" -c "import sys; '
    'sys.exit(0 if sys.version_info >= (3, 10) else 1)" '
    ">nul 2>&1",
    "if errorlevel 1 goto :bad_explicit_python",
    "goto :run_explicit",
    "",
    ":run_bundled",
    '"%PY%" "%APP%" %*',
    "exit /b %ERRORLEVEL%",
    "",
    ":run",
    '%PY% "%APP%" %*',
    "exit /b %ERRORLEVEL%",
    "",
    ":run_explicit",
    '"%CYPHERLIBRARY_PYTHON%" "%APP%" %*', 
    "exit /b %ERRORLEVEL%",
    "",
    ":missing_app",
    "echo O LIV nao conseguiu iniciar: falta o arquivo do aplicativo",
    "echo nesta pasta. Baixe o LIV de novo e descompacte a pasta",
    "echo inteira antes de abrir. 1>&2",
    "echo CypherLibrary could not start: the app file is missing;",
    "echo download it again and extract the whole folder. 1>&2",
    "pause",
    "exit /b 1",
    "",
    ":no_home",
    "echo O LIV nao conseguiu iniciar: nao achei a pasta de dados do",
    "echo seu usuario para guardar a prateleira. 1>&2",
    "echo CypherLibrary could not start: cannot find your local app",
    "echo data folder to keep the shelf in. 1>&2",
    "pause",
    "exit /b 1",
    "",
    ":no_python",
    "echo O LIV nao conseguiu iniciar: o Python embutido do pacote",
    "echo nao foi encontrado e nenhum Python 3.10 ou mais novo esta",
    "echo instalado. Baixe o LIV de novo e descompacte a pasta",
    "echo inteira, sem apagar a pasta python de dentro dela. 1>&2",
    "echo CypherLibrary could not start: the bundled Python is",
    "echo missing and no Python 3.10 or newer is installed.",
    "echo Download it again and extract the whole folder. 1>&2",
    "pause",
    "exit /b 1",
    "",
    ":bad_explicit_python",
    "echo O LIV nao conseguiu iniciar: CYPHERLIBRARY_PYTHON nao",
    "echo aponta para um Python 3.10 ou mais novo. 1>&2",
    "echo CypherLibrary could not start: CYPHERLIBRARY_PYTHON does",
    "echo not name a Python 3.10 or newer interpreter. 1>&2",
    "pause",
    "exit /b 1",
]
LAUNCHER = "\r\n".join(_LAUNCHER_LINES) + "\r\n"

# The shortcut target: bundled pythonw.exe (no console) running
# this bootstrap, which hands over to cypherlibrary.winlauncher
# inside the .pyz. The .cmd above stays as the diagnostic path
# that shows the same launcher's output in a console.
WINDOWLESS_LAUNCHER = """\
\"\"\"LIV windowless launcher: no black terminal, ever.

Run by the bundled pythonw.exe from the desktop/Start Menu
shortcut. All logic lives in cypherlibrary.winlauncher inside
cypherlibrary.pyz beside this file: start the reader, wait until
it answers, open the browser; any failure becomes a Portuguese
message box plus liv-erro.log in the shelf folder. Even a broken
install (missing .pyz) is caught here and shown, never silent.
\"\"\"

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path


def _show_failure(exc):
    shelf = Path(os.environ.get("CYPHERLIBRARY_DATA")
                 or Path(os.environ.get("LOCALAPPDATA", "."))
                 / "CypherLibrary")
    log = shelf / "liv-erro.log"
    try:
        shelf.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as handle:
            handle.write(
                "\\n[" + datetime.now().isoformat(timespec="seconds")
                + "] O LIV nao conseguiu iniciar.\\n"
                + "".join(traceback.format_exception(exc)))
    except OSError:
        pass
    text = ("O LIV não conseguiu iniciar.\\n\\n"
            "O erro foi registrado em:\\n" + str(log) + "\\n\\n"
            "Tente abrir de novo. Se continuar, envie esse arquivo "
            "para quem te passou o LIV.")
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None, text, "LIV — Biblioteca", 0x00010010)
    except Exception:
        print(text, file=sys.stderr)


try:
    sys.path.insert(0, str(Path(__file__).resolve().parent
                           / "cypherlibrary.pyz"))
    from cypherlibrary.winlauncher import main
except BaseException as exc:  # broken install: still visible
    _show_failure(exc)
    raise SystemExit(1)

if __name__ == "__main__":
    raise SystemExit(main())
"""

README_FIRST = """\
CypherLibrary (LIV) — leia isto primeiro / read this first
==========================================================

O que é / What this is
----------------------
Uma cópia clicável da CypherLibrary, a biblioteca descentralizada e
colaborativa. Descompacte esta pasta onde quiser e dê clique duplo
em CypherLibrary.cmd: o LIV abre na janela dele ("LIV —
Biblioteca"), só na sua máquina, e funciona offline, sem janela
preta de terminal e sem virar aba do navegador. Na prateleira
vazia, o botão "Colocar as obras iniciais na prateleira" abastece
a prateleira com um clique, sem terminal.
Não precisa instalar Python nem
nenhum outro programa: o interpretador vem embutido na pasta
python, junto da licença dele (python/LICENSE.txt). A prateleira
fica em %LOCALAPPDATA%\\CypherLibrary, a menos que você defina a
variável CYPHERLIBRARY_DATA; trocar esta pasta por uma versão nova
mantém a sua prateleira. Clicar de novo só reabre a janela do
LIV na prateleira que já está rodando. Se algo der errado, uma
caixa de mensagem em português explica e aponta o registro
liv-erro.log na pasta da prateleira — nunca uma janela preta
muda.

A clickable copy of CypherLibrary, the uncensorable library.
Extract this folder anywhere and double-click CypherLibrary.cmd:
the LIV opens in its own window ("LIV — Biblioteca"), on your
machine only, offline — not as a browser tab. On an empty shelf,
the "Put the starter works on my shelf" button stocks the shelf
in one click, no terminal.
No Python or other program needs installing: the interpreter is
bundled in the python folder, with its license
(python/LICENSE.txt). The shelf lives in
%LOCALAPPDATA%\\CypherLibrary unless CYPHERLIBRARY_DATA is set, so
replacing this folder with a newer version keeps your shelf.
Clicking again just reopens the LIV window on the running reader.
If anything fails, a Portuguese message box explains and names
the liv-erro.log in the shelf folder — never a silent black
window.

Limites honestos / Honest limits
--------------------------------
- Este pacote NÃO tem assinatura digital. O Windows SmartScreen
  pode avisar que impediu um aplicativo não reconhecido de
  iniciar. Só continue com uma cópia baixada de uma fonte em que
  você confia, conferindo antes o SHA-256 dela.
- This package is UNSIGNED. Windows SmartScreen may warn that it
  prevented an unrecognized app from starting. Only continue for
  a copy you downloaded from a source you trust, and check its
  SHA-256 against the published checksum first.
- O Python embutido é para Windows 64 bits (amd64).
- The bundled Python is for 64-bit Windows (amd64).
- Não há atualização automática: versão nova é um download novo.
- There is no auto-update. A new version is a new download.
- A janela do LIV é desenhada pelo Edge em modo aplicativo
  (perfil próprio na pasta liv-janela da prateleira); se o Edge
  não existir na máquina, o LIV abre no navegador padrão e
  registra isso no liv.log.
- The LIV window is rendered by Edge in app mode (its own
  profile in the shelf's liv-janela folder); if Edge is absent,
  the LIV opens in the default browser and logs that fallback.

O aplicativo de arquivo único aqui dentro (cypherlibrary.pyz) é a
mesma construção determinística que qualquer pessoa reproduz do
código-fonte e confere pelo SHA-256; manifest.json registra esse
hash e a versão do Python embutido.
"""

_BASE_ENTRY_MODES = {
    f"{_FOLDER}/": 0o755,
    f"{PYTHON_DIR}/": 0o755,
    LAUNCHER_PATH: 0o755,
    WINDOWLESS_LAUNCHER_PATH: 0o644,
    LICENSE_PATH: 0o644,
    MANIFEST_PATH: 0o644,
    README_PATH: 0o644,
    PYZ_PATH: 0o644,
}


def _entry_mode(name: str) -> int | None:
    """Mode for a package entry, or None if the entry is unexpected."""
    if name in _BASE_ENTRY_MODES:
        return _BASE_ENTRY_MODES[name]
    if name.startswith(f"{PYTHON_DIR}/"):
        leaf = name[len(PYTHON_DIR) + 1:]
        if leaf and "/" not in leaf and "\\" not in leaf:
            return 0o755 if leaf in ("python.exe", "pythonw.exe") \
                else 0o644
    return None


class WindowsPackageError(ValueError):
    """The Windows package cannot be built as requested."""


@dataclass
class WindowsReport:
    package: str
    checksum_file: str
    version: str
    files: int
    package_sha256: str


@dataclass
class WindowsVerifyReport:
    ok: bool
    version: str = ""
    files: int = 0
    problems: list[str] = field(default_factory=list)


def _read_package_version(source: Path) -> str:
    try:
        return _macos_version(source)
    except MacOSPackageError as exc:
        raise WindowsPackageError(str(exc)) from None


def _manifest(version: str, pyz_sha256: str) -> dict:
    return {
        "app_sha256": pyz_sha256,
        "format": MANIFEST_FORMAT,
        "name": "CypherLibrary",
        "python": {
            "embed_zip_sha256": EMBED_PYTHON_SHA256,
            "source": EMBED_PYTHON_URL,
            "version": EMBED_PYTHON_VERSION,
        },
        "version": version,
    }


def _manifest_bytes(version: str, pyz_sha256: str) -> bytes:
    text = json.dumps(
        _manifest(version, pyz_sha256), indent=2, sort_keys=True
    )
    return (text + "\n").encode("utf-8")


def _check_embed_bytes(raw: bytes) -> bytes:
    digest = hashlib.sha256(raw).hexdigest()
    if digest != EMBED_PYTHON_SHA256:
        raise WindowsPackageError(
            f"Python embeddable zip SHA-256 is {digest}, expected "
            f"the pinned {EMBED_PYTHON_SHA256} for "
            f"{EMBED_PYTHON_FILENAME}; refusing to bundle "
            "unverified interpreter bytes"
        )
    return raw


def fetch_embed_zip(explicit: str | Path | None = None) -> bytes:
    """Return the pinned embeddable zip, verified by SHA-256.

    Source order: an explicit path, ``CYPHERLIBRARY_PYTHON_EMBED_ZIP``,
    the cache outside the repo (``CYPHERLIBRARY_EMBED_CACHE`` or
    ``~/.cache/cypherlibrary``), then a download from the pinned
    python.org URL into that cache. Any hash mismatch refuses
    loudly; unverified interpreter bytes are never bundled.
    """
    chosen = explicit or os.environ.get(EMBED_ZIP_ENV)
    if chosen:
        raw = _read_regular_capped(Path(chosen), MAX_EMBED_BYTES)
        if raw is None:
            raise WindowsPackageError(
                f"Python embeddable zip is missing or too large: "
                f"{chosen}"
            )
        return _check_embed_bytes(raw)
    cache_dir = Path(
        os.environ.get(EMBED_CACHE_ENV)
        or Path.home() / ".cache" / "cypherlibrary"
    )
    cached = cache_dir / EMBED_PYTHON_FILENAME
    if cached.is_file() and not cached.is_symlink():
        raw = _read_regular_capped(cached, MAX_EMBED_BYTES)
        if raw is not None and \
                hashlib.sha256(raw).hexdigest() == EMBED_PYTHON_SHA256:
            return raw
    try:
        request = urllib.request.Request(
            EMBED_PYTHON_URL,
            headers={"User-Agent": "cypherlibrary-package-builder"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read(MAX_EMBED_BYTES + 1)
    except (urllib.error.URLError, OSError) as exc:
        raise WindowsPackageError(
            f"could not download {EMBED_PYTHON_URL} ({exc}); "
            f"set {EMBED_ZIP_ENV} to a local copy of "
            f"{EMBED_PYTHON_FILENAME}"
        ) from None
    if len(raw) > MAX_EMBED_BYTES:
        raise WindowsPackageError(
            "downloaded Python embeddable zip exceeds the size cap"
        )
    _check_embed_bytes(raw)
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(raw)
    except OSError:
        pass  # the cache is a convenience, never a build gate
    return raw


def _embed_files(raw: bytes) -> dict[str, bytes]:
    """Package entries for the bundled interpreter, ._pth rewritten."""
    files: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS:
                raise WindowsPackageError(
                    "Python embeddable zip has too many entries"
                )
            for info in infos:
                name = info.filename
                if (name.endswith("/") or "/" in name
                        or "\\" in name or name in ("", ".", "..")):
                    raise WindowsPackageError(
                        f"unexpected entry in Python embeddable "
                        f"zip: {name!r}"
                    )
                if name in files:
                    raise WindowsPackageError(
                        f"duplicate entry in Python embeddable "
                        f"zip: {name}"
                    )
                if info.file_size > MAX_MEMBER_BYTES:
                    raise WindowsPackageError(
                        f"entry too large in Python embeddable "
                        f"zip: {name}"
                    )
                files[f"{PYTHON_DIR}/{name}"] = archive.read(info)
    except zipfile.BadZipFile:
        raise WindowsPackageError(
            "Python embeddable zip is not a readable zip archive"
        ) from None
    missing = sorted(
        name for name in _REQUIRED_EMBED_ENTRIES
        if f"{PYTHON_DIR}/{name}" not in files
    )
    if missing:
        raise WindowsPackageError(
            "Python embeddable zip is missing entries the app "
            f"needs: {', '.join(missing)}"
        )
    if not files[PYTHON_EXE_PATH].startswith(b"MZ"):
        raise WindowsPackageError(
            "bundled python.exe is not a Windows executable"
        )
    files[PYTHON_PTH_PATH] = _PTH_CONTENT.encode("utf-8")
    files[f"{PYTHON_DIR}/"] = b""
    return files


def _package_files(source: Path, version: str,
                   embed_raw: bytes | None = None) -> dict[str, bytes]:
    try:
        pyz = _build_pyz_bytes(source)
    except DebError as exc:
        raise WindowsPackageError(str(exc)) from None
    license_file = source / "LICENSE"
    if license_file.is_symlink() or not license_file.is_file():
        raise WindowsPackageError(
            "LICENSE is missing or a symlink; refusing to build"
        )
    license_bytes = _read_regular_capped(license_file, MAX_MEMBER_BYTES)
    if license_bytes is None:
        raise WindowsPackageError("LICENSE is unreadable or too large")
    if embed_raw is None:
        embed_raw = fetch_embed_zip()
    files = {
        LAUNCHER_PATH: LAUNCHER.encode("utf-8"),
        WINDOWLESS_LAUNCHER_PATH:
            WINDOWLESS_LAUNCHER.encode("utf-8"),
        LICENSE_PATH: license_bytes,
        MANIFEST_PATH: _manifest_bytes(
            version, hashlib.sha256(pyz).hexdigest()
        ),
        README_PATH: README_FIRST.encode("utf-8"),
        PYZ_PATH: pyz,
    }
    files.update(_embed_files(_check_embed_bytes(embed_raw)))
    for name in _BASE_ENTRY_MODES:
        if name.endswith("/"):
            files[name] = b""
    return files


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    """Deterministic zip: sorted entries, epoch dates, fixed modes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(
        buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix, so external_attr means mode
            kind = stat.S_IFDIR if name.endswith("/") else stat.S_IFREG
            info.external_attr = (kind | _entry_mode(name)) << 16
            archive.writestr(info, files[name])
    return buffer.getvalue()


def build_windows_package(source_dir: str | Path,
                          out_dir: str | Path,
                          embed_zip: str | Path | None = None,
                          ) -> WindowsReport:
    """Build ``CypherLibrary-<version>-windows.zip`` plus its ``.sha256``.

    Deterministic and unsigned; refuses to overwrite an existing
    package or checksum file.
    """
    source = Path(source_dir)
    out = Path(out_dir)
    version = _read_package_version(source)
    files = _package_files(source, version,
                           fetch_embed_zip(embed_zip))
    total = sum(len(data) for data in files.values())
    if total > MAX_TOTAL_BYTES:
        raise WindowsPackageError(
            "files to package exceed the total size cap"
        )
    package_bytes = _zip_bytes(files)
    if len(package_bytes) > MAX_PACKAGE_BYTES:
        raise WindowsPackageError(
            "built package exceeds the size cap verify enforces; "
            "refusing to emit a package verify would reject"
        )
    name = f"CypherLibrary-{version}-windows.zip"
    package_path = out / name
    checksum_path = out / f"{name}.sha256"
    for path in (package_path, checksum_path):
        if path.exists() or path.is_symlink():
            raise WindowsPackageError(
                f"refusing to overwrite existing file: {path}"
            )
    digest = hashlib.sha256(package_bytes).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        with open(package_path, "xb") as handle:
            written.append(package_path)
            handle.write(package_bytes)
        with open(checksum_path, "xb") as handle:
            written.append(checksum_path)
            handle.write(f"{digest}  {name}\n".encode("utf-8"))
    except FileExistsError:
        for path in written:
            path.unlink(missing_ok=True)
        raise WindowsPackageError(
            "refusing to overwrite existing file in the output directory"
        ) from None
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return WindowsReport(
        package=str(package_path),
        checksum_file=str(checksum_path),
        version=version,
        files=sum(1 for name in files if not name.endswith("/")),
        package_sha256=digest,
    )


def verify_windows_package(package_path: str | Path,
                           checksum_path: str | Path | None = None,
                           source_dir: str | Path | None = None,
                           ) -> WindowsVerifyReport:
    """Verify a package as hostile input; extracts and installs nothing.

    The entry set must be exactly the package layout — no extra,
    missing, duplicate, absolute, traversing, or symlinked entries —
    with the deterministic dates/modes/compression the builder
    writes, the launcher and README byte-identical to their
    templates, a ``manifest.json`` whose fields match the expected
    package (including the recorded SHA-256 of the bundled app),
    and size caps throughout. With ``source_dir`` the bundled app
    and license must additionally match that tree byte for byte and
    the package version must be its package ``__version__``.
    """
    problems: list[str] = []

    def problem(message: str) -> None:
        if len(problems) < MAX_PROBLEMS:
            problems.append(message)

    path = Path(package_path)
    raw = _read_regular_capped(path, MAX_PACKAGE_BYTES)
    if raw is None:
        return WindowsVerifyReport(
            ok=False,
            problems=[
                "package is missing, not a regular file, or too large"
            ],
        )
    if checksum_path is not None:
        checksum_raw = _read_regular_capped(
            Path(checksum_path), MAX_CHECKSUM_BYTES
        )
        if checksum_raw is None:
            problem("checksum file is missing or too large")
        else:
            try:
                line = checksum_raw.decode("utf-8").strip()
            except UnicodeDecodeError:
                line = ""
            match = _CHECKSUM_RE.match(line)
            if not match:
                problem("checksum file is malformed")
            else:
                if match.group(2) != path.name:
                    problem("checksum file names a different package")
                if match.group(1) != hashlib.sha256(raw).hexdigest():
                    problem("package SHA-256 does not match checksum file")

    entries: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if archive.comment:
                problem("package carries a zip archive comment")
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS:
                problem("package has too many entries")
            names = [info.filename for info in infos]
            if names != sorted(names):
                problem("package entries are not sorted")
            seen: set[str] = set()
            total = 0
            for info in infos:
                name = info.filename
                if name in seen:
                    problem(f"duplicate entry: {name}")
                    continue
                seen.add(name)
                if (name.startswith("/") or "\\" in name
                        or ".." in name.split("/")):
                    problem(f"entry escapes the package: {name!r}")
                    continue
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    problem(f"entry is a symlink: {name}")
                    continue
                if info.create_system != 3:
                    problem(f"entry has no Unix mode: {name}")
                if info.date_time != _ZIP_DATE:
                    problem(f"entry embeds a build timestamp: {name}")
                if info.compress_type != zipfile.ZIP_DEFLATED:
                    problem(f"entry is not deflate-compressed: {name}")
                if info.flag_bits & 0x1:
                    problem(f"entry is encrypted: {name}")
                    continue
                if info.extra:
                    problem(f"entry carries a zip extra field: {name}")
                expected_mode = _entry_mode(name)
                if expected_mode is None:
                    problem(f"unexpected entry: {name}")
                    continue
                kind = stat.S_IFDIR if name.endswith("/") else stat.S_IFREG
                if mode != kind | expected_mode:
                    problem(
                        f"entry {name} has mode {mode:o}, "
                        f"expected {kind | expected_mode:o}"
                    )
                if info.file_size > MAX_MEMBER_BYTES:
                    problem(f"entry too large: {name}")
                    continue
                total += info.file_size
                if total > MAX_TOTAL_BYTES:
                    problem("entries exceed the total size cap")
                    break
                try:
                    data = archive.read(info)
                except (zipfile.BadZipFile, RuntimeError, OSError,
                        EOFError) as exc:
                    problem(
                        f"entry unreadable: {name} "
                        f"({exc.__class__.__name__})"
                    )
                    continue
                if len(data) != info.file_size:
                    problem(f"entry truncated: {name}")
                    continue
                entries[name] = data
    except zipfile.BadZipFile:
        problem("package is not a readable zip archive")
    for name in sorted(_BASE_ENTRY_MODES):
        if name not in entries:
            problem(f"missing entry: {name}")
    for leaf in sorted(_REQUIRED_EMBED_ENTRIES):
        if f"{PYTHON_DIR}/{leaf}" not in entries:
            problem(f"missing bundled Python entry: {leaf}")
    if entries.get(PYTHON_PTH_PATH) not in (
            None, _PTH_CONTENT.encode("utf-8")):
        problem("bundled python312._pth differs from the template")
    exe = entries.get(PYTHON_EXE_PATH)
    if exe is not None and not exe.startswith(b"MZ"):
        problem("bundled python.exe is not a Windows executable")

    version = ""
    pyz = entries.get(PYZ_PATH, b"")
    manifest_raw = entries.get(MANIFEST_PATH)
    if manifest_raw is not None:
        try:
            manifest = json.loads(manifest_raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            manifest = None
            problem("manifest.json does not parse")
        if isinstance(manifest, dict):
            candidate = manifest.get("version", "")
            if isinstance(candidate, str) and _VERSION_RE.match(candidate):
                version = candidate
            else:
                problem(
                    "manifest.json version is not a package version: "
                    f"{candidate!r}"
                )
            expected = _manifest(
                version, hashlib.sha256(pyz).hexdigest() if pyz else ""
            )
            if version and manifest != expected:
                for key in sorted(set(manifest) | set(expected)):
                    if manifest.get(key) != expected.get(key):
                        problem(
                            f"manifest.json field {key} is "
                            f"{manifest.get(key)!r}, expected "
                            f"{expected.get(key)!r}"
                        )
            recorded = manifest.get("app_sha256")
            if pyz and recorded != hashlib.sha256(pyz).hexdigest():
                problem(
                    "bundled app does not match the SHA-256 recorded "
                    "in manifest.json"
                )
        elif manifest is not None:
            problem("manifest.json is not an object")
    if entries.get(LAUNCHER_PATH) not in (None, LAUNCHER.encode("utf-8")):
        problem("launcher differs from the template")
    if entries.get(WINDOWLESS_LAUNCHER_PATH) not in (
            None, WINDOWLESS_LAUNCHER.encode("utf-8")):
        problem("windowless launcher differs from the template")
    if entries.get(README_PATH) not in (None, README_FIRST.encode("utf-8")):
        problem("README-FIRST.txt differs from the template")
    if pyz:
        _check_pyz(pyz, problems)
    if source_dir is not None:
        source = Path(source_dir)
        try:
            source_version = _read_package_version(source)
            expected_files = _package_files(source, source_version)
        except WindowsPackageError as exc:
            problem(f"source tree cannot be packaged: {exc}")
        else:
            if version and version != source_version:
                problem(
                    f"package version {version!r} is not the source "
                    f"package version {source_version!r}"
                )
            for name in sorted(expected_files):
                if name in entries and entries[name] != expected_files[name]:
                    problem(f"entry differs from the source build: {name}")
            for name in sorted(entries):
                if name not in expected_files:
                    problem(f"entry not in the source build: {name}")
    return WindowsVerifyReport(
        ok=not problems,
        version=version,
        files=sum(1 for name in entries if not name.endswith("/")),
        problems=problems[:MAX_PROBLEMS],
    )
