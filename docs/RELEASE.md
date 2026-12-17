# Building and verifying a release

There is no signed installer or package-index release yet, and Python
3.10+ is still required. What exists is a reproducible source archive,
a reproducible single-file app (`cypherlibrary.pyz`), and a
reproducible native package for Debian-style Linux (`.deb`, unsigned),
a reproducible macOS app bundle (`.zip`, unsigned and not
notarized), and a reproducible Windows package folder (`.zip`,
unsigned): the same
tree always builds byte-identical output, so anyone can check that a
downloaded archive or app file is exactly what a checkout produces.

## Versioning

Every published release bumps the version, the way programmers do
(semantic versioning): a fix or small update raises the patch number
(0.1.1 -> 0.1.2 -> 0.1.3 ...), a relevant new feature raises the
minor number, and a breaking/incompatible change raises the major
number. Different software is never republished under the same
version or the same file name: if the bytes a user can download
changed, the version changed, so anyone can tell the new software
from the old by its name alone. The version lives in
`pyproject.toml`, `cypherlibrary/__init__.py` (`__version__`, the
build refuses when the two disagree), and the NSIS default in
`packaging/windows/cypherlibrary.nsi`; the site download links and
printed SHA-256 hashes are updated in the same change, and the
previous release's files are removed from the site so nobody
downloads the old build thinking it is the new one. (Recorded
2026-12-17, when the opt-in network + premium redesign release
initially shipped as 0.1.0 and was corrected to 0.1.1.)

## Build

```bash
.venv/bin/python -m pytest tests/ -q        # must pass first
.venv/bin/python scripts/build_release.py build . dist
```

This writes `dist/cypherlibrary-<version>.tar.gz` and
`dist/cypherlibrary-<version>.tar.gz.sha256`. The archive is built
from an allowlist only (project documents, `cypherlibrary/`, `docs/`,
`scripts/`, `tests/`, packaging metadata) — shelf data, keys, caches,
and virtualenvs cannot enter it, a symlinked allowlisted file refuses
the build, and an existing archive is never overwritten. Inside the
archive, `SHA256SUMS` lists every file with its SHA-256.

## Verify a download

```bash
.venv/bin/python scripts/build_release.py verify \
    cypherlibrary-<version>.tar.gz cypherlibrary-<version>.tar.gz.sha256
```

Verification treats the archive as hostile input: size and member
caps, regular files only under one `cypherlibrary-<version>/` prefix,
no traversal or duplicate names, and every file must match the
manifest — an unlisted extra file fails verification. The caps bind
the work verification itself does, not only what it accepts: refused
members count toward the member cap, the decompressed stream has its
own budget so skipping a refused member cannot make verification
inflate gigabytes of zeros, the problem list is capped, and the
archive and checksum file must be regular files read under a cap (a
FIFO or device is refused, never read). Building refuses anything
verification would reject — too many files, an oversized file or
total, or a compressed archive past the size cap — instead of
emitting an unverifiable archive. To check the
archive against source instead, rebuild it from a checkout of the same
version and compare the SHA-256: reproducible means identical bytes.

## Single-file app

```bash
.venv/bin/python scripts/build_zipapp.py    # writes dist/cypherlibrary.pyz
python3 dist/cypherlibrary.pyz --help
```

`cypherlibrary.pyz` is a standard-library zipapp that runs every
command with no install and nothing beyond Python 3.10+ — the native
Ed25519 library cannot load from inside a zip archive, so signing
falls back to a standard-library-only implementation with the same
keys and signatures when the native library is absent (slower, not
constant-time; the installed package remains the preferred path for
regular publishing). The build is deterministic the same way the
source archive is: an allowlist only (the package's `.py` files, a
generated `__main__.py` entry point, `LICENSE` — no tests, caches,
shelf data, or keys; a symlinked package file refuses the build),
sorted entries, fixed timestamps, and the builder prints the
SHA-256, so a downloaded `.pyz` is checked by rebuilding it from the
same tree and comparing. It is still not a signed native installer:
Python 3.10+ must already be present, and there is no auto-update.

## Native package (Debian-style Linux, unsigned)

```bash
.venv/bin/python scripts/build_deb.py build . dist
.venv/bin/python scripts/build_deb.py verify \
    dist/cypherlibrary-<version>_all.deb \
    dist/cypherlibrary-<version>_all.deb.sha256
sudo dpkg -i dist/cypherlibrary-<version>_all.deb
```

The `.deb` is constructed in pure standard-library Python
(`cypherlibrary/debpackage.py`): an `ar` archive holding
`debian-binary`, `control.tar.gz`, and `data.tar.gz`, with sorted
entries, zeroed timestamps and ownership, and a checksum file beside
it, so the same tree builds byte-identical output. It installs the
single-file app under `/usr/lib/cypherlibrary/`, a `cypherlibrary`
command and a `cypherlibrary-reader` launcher (reader on a per-user
shelf under the XDG data directory) under `/usr/bin/`, and a desktop
entry under `/usr/share/applications/`, so the reader is clickable.
There are deliberately no maintainer scripts: installing runs no
project code as root. `python3 (>= 3.10)` is a declared dependency,
not bundled. Verification treats the package as hostile input —
exactly the three `ar` members, capped tar members, no traversal,
duplicate, or unexpected installed files, exact launcher/desktop
templates, the installed app checked as a deterministic zipapp, and
every installed file matched against `md5sums` — and installs
nothing. The package is **unsigned**: no repository or package
signature is created, and signing (certificates, accounts, cost, per
platform) is a maintainer decision that has not been made yet.
Verification proves structure and integrity, not who built it.

## Native package (macOS app bundle, unsigned)

```bash
.venv/bin/python scripts/build_macos_app.py build . dist
.venv/bin/python scripts/build_macos_app.py verify \
    dist/CypherLibrary-<version>-macos.zip \
    dist/CypherLibrary-<version>-macos.zip.sha256 .
unzip dist/CypherLibrary-<version>-macos.zip
```

The bundle is constructed in pure standard-library Python
(`cypherlibrary/macospackage.py`): a deterministic `.zip` (sorted
entries, zip-epoch timestamps, fixed modes and compression, a
checksum file beside it) holding `CypherLibrary.app` — the same
single-file app under `Contents/Resources/`, an `Info.plist` naming
the bundle and recording the app's SHA-256, a shell launcher as
`Contents/MacOS/CypherLibrary` (executable bit preserved in the zip)
that finds Python 3.10+ and opens the reader on a per-user shelf
under `~/Library/Application Support/CypherLibrary`
(`CYPHERLIBRARY_DATA` overrides the shelf, `CYPHERLIBRARY_PYTHON`
the interpreter), the license, and a `README-FIRST.txt`. The
optional source-directory argument to `verify` additionally checks
the bundled app and license byte for byte against that tree.
Verification treats the package as hostile input — exactly the
bundle entry set, no extra/missing/duplicate/absolute/traversing/
symlinked entries, capped sizes, exact launcher and README
templates, a parseable `Info.plist` whose fields match, and the
bundled app checked against its recorded hash — and extracts and
installs nothing. The bundle is **unsigned and not notarized**: the
first-launch check will warn, so it must be opened with a
right-click (Control-click) the first time, and only from a source
whose checksum was checked. Signing and notarization (developer
account, certificates, cost) are a maintainer decision that has not
been made yet. Python 3.10+ is required, not bundled, and there is
no auto-update. Verification proves structure and integrity, not
who built it.

## Native package (Windows folder, unsigned)

```bash
.venv/bin/python scripts/build_windows_package.py build . dist
.venv/bin/python scripts/build_windows_package.py verify \
    dist/CypherLibrary-<version>-windows.zip \
    dist/CypherLibrary-<version>-windows.zip.sha256 .
```

The package is constructed in pure standard-library Python
(`cypherlibrary/winpackage.py`): a deterministic `.zip` (sorted
entries, zip-epoch timestamps, fixed modes and compression, a
checksum file beside it) holding a `CypherLibrary` folder — the
same single-file app, the official Python embeddable distribution
for Windows amd64 under `python\` (pinned by version and SHA-256
in `winpackage.py`; the builder fetches it from python.org, caches
it outside the repo, and refuses any other bytes — so double-click
works with no Python installed, which the first real Windows user
proved was necessary), a `liv_launcher.pyw` windowless launcher (the installer
shortcut and finish-page run target the bundled `pythonw.exe`
on it — no black terminal; it waits for the reader to answer
HTTP before opening the LIV's own app window (Edge app mode,
`--app` with a dedicated profile in the shelf's `liv-janela`
folder; the default browser is a logged fallback only when Edge
is absent or fails to start — see docs/WINDOWS_APP.md for the
choice and tradeoffs), reuses an already-running
reader on a second click, falls back across ports, and turns
every failure into a Portuguese message box plus `liv-erro.log`
in the shelf folder), a `CypherLibrary.cmd` diagnostic launcher
(CRLF, as batch labels require) running the same logic in a
console, preferring the bundled interpreter and
falls back to a system Python 3.10+ via the `py` launcher or
`python` (running the version check, which rejects the Microsoft
Store stub), with Portuguese-first error messages, and opens the
reader on a per-user shelf
under `%LOCALAPPDATA%\CypherLibrary` (`CYPHERLIBRARY_DATA`
overrides the shelf, `CYPHERLIBRARY_PYTHON` the interpreter), a
`manifest.json` recording the version, the app's SHA-256 and the
bundled Python's version and embed-zip SHA-256, the license (and
the PSF license inside `python\LICENSE.txt`), and a
`README-FIRST.txt`. The optional source-directory
argument to `verify` additionally checks the bundled app and
license byte for byte against that tree. Verification treats the
package as hostile input — exactly the package entry set, no
extra/missing/duplicate/absolute/traversing/symlinked entries,
capped sizes, exact launcher and README templates, a manifest
whose fields match, and the bundled app checked against its
recorded hash — and extracts and installs nothing. The package is
**unsigned**: SmartScreen may warn on first launch, so it should
only be opened from a source whose checksum was checked. Signing
is optional post-v1.0 polish. The bundled interpreter is
amd64-only; there is no auto-update. Verification proves
structure and integrity, not who built it.

## Windows installer (NSIS wizard, unsigned)

```bash
.venv/bin/python scripts/build_windows_installer.py . dist
# writes dist/CypherLibrary-Setup-<version>.exe (+ .sha256)
```

The installer is the primary Windows download: a Portuguese
step-by-step wizard (welcome, license, location, progress, finish
with "Abrir o LIV agora"), per-user install under
`%LOCALAPPDATA%\Programs\CypherLibrary` with no administrator
prompt, a desktop shortcut "LIV — Biblioteca" and a Start Menu
entry with the LIV icon (`packaging/windows/liv.ico`, regenerated
by `packaging/windows/make_icon.py`), and a registered uninstaller
that removes the program and shortcuts while preserving the user's
shelf in `%LOCALAPPDATA%\CypherLibrary`. The payload is exactly
the Windows package contents above (single-file app + bundled
Python embeddable + launcher), so no Python prerequisite exists.
Building requires NSIS 3.x (`makensis`) on the build machine — the
builder fails with a clear message when it is absent; NSIS is a
build-time tool only, never a user prerequisite. The script is
`packaging/windows/cypherlibrary.nsi`. The installer is
**unsigned**: SmartScreen may warn on first launch. It cannot be
executed on the Linux build VM; structure and payload are verified
here, and a real Windows install is the end-to-end proof.

## Signing (operator step, not automated)

An unsigned checksum proves the archive matches its manifest, not who
built it. Before publishing, the maintainer signs the `.sha256` file
with a key kept outside this repository and publishes the signature and
the public key fingerprint alongside it. No signing key, and no
automation that holds one, belongs in this tree; that is deliberate,
so a compromised checkout cannot mint a "signed" release.

## Still missing

Signing the Linux package, signing and notarizing the macOS bundle,
signing the Windows installer/package, and a package-index release — all optional
post-v1.0 polish, none a v1.0 gate. This document and tooling are
the verifiable step before those, not a substitute for them.
