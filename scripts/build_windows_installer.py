#!/usr/bin/env python3
"""Build the CypherLibrary (LIV) Windows installer (.exe) with NSIS.

Usage:
    python scripts/build_windows_installer.py [source-dir] [out-dir]

Produces CypherLibrary-Setup-<version>.exe: a Portuguese step-by-step
wizard, per-user install (no administrator), desktop and Start Menu
shortcuts with the LIV icon, and an uninstaller that preserves the
user's shelf. The payload is exactly the Windows package contents
(cypherlibrary.pyz + bundled Python embeddable + launcher), so no
Python prerequisite exists on the target machine.

Requires NSIS (`makensis`, 3.x) on the build machine. The installer
is unsigned — SmartScreen may warn on first launch; signing is
optional post-v1.0 polish (docs/RELEASE.md).
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary.winpackage import (
    WindowsPackageError,
    build_windows_package,
)


def build_installer(source: Path, out: Path) -> Path:
    makensis = shutil.which("makensis")
    if makensis is None:
        raise WindowsPackageError(
            "makensis (NSIS 3.x) not found on this machine; install "
            "NSIS to build the Windows installer "
            "(docs/RELEASE.md records the requirement)")
    nsi = source / "packaging" / "windows" / "cypherlibrary.nsi"
    icon = source / "packaging" / "windows" / "liv.ico"
    license_file = source / "LICENSE"
    for needed in (nsi, icon, license_file):
        if not needed.is_file():
            raise WindowsPackageError(f"missing {needed}")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="liv-installer-") as tmp:
        tmp_path = Path(tmp)
        report = build_windows_package(str(source), str(tmp_path))
        payload = tmp_path / "payload"
        payload.mkdir()
        with zipfile.ZipFile(report.package) as zf:
            for name in zf.namelist():
                # Package layout is CypherLibrary/<files>; the
                # installer root is the install dir itself.
                rel = name.split("/", 1)[1] if "/" in name else name
                if not rel or rel.endswith("/"):
                    continue
                target = payload / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(name))
        version = report.version
        exe = out / f"CypherLibrary-Setup-{version}.exe"
        cmd = [
            makensis,
            f"-DVERSION={version}",
            f"-DPAYLOAD={payload}",
            f"-DOUTFILE={exe.resolve()}",
            f"-DICON={icon.resolve()}",
            f"-DLICENSE={license_file.resolve()}",
            str(nsi.resolve()),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0 or not exe.is_file():
            raise WindowsPackageError(
                "makensis failed:\n" + proc.stdout + proc.stderr)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (out / (exe.name + ".sha256")).write_text(
        f"{digest}  {exe.name}\n", encoding="utf-8")
    print(f"built {exe}")
    print(f"  version {version}, {exe.stat().st_size} bytes")
    print(f"  sha256 {digest}")
    print("  unsigned: SmartScreen may warn on first launch; "
          "signing is optional post-v1.0 polish (docs/RELEASE.md)")
    return exe


def main(argv: list[str]) -> int:
    source = Path(argv[0]) if len(argv) > 0 else Path(".")
    out = Path(argv[1]) if len(argv) > 1 else Path("dist")
    try:
        build_installer(source, out)
    except WindowsPackageError as exc:
        print(f"build refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
