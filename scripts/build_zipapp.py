#!/usr/bin/env python3
"""Build ``cypherlibrary.pyz``: CypherLibrary as one runnable file.

Usage:
    python scripts/build_zipapp.py [output] [--source DIR]

The output is a standard-library zipapp: anyone with Python 3.10+ can
run it with no install and no dependencies —

    python3 cypherlibrary.pyz --version
    python3 cypherlibrary.pyz --data ./shelf read --open

— because the package's one native dependency (Ed25519 signing) has a
standard-library-only fallback for exactly this case; when the native
library happens to be installed for that interpreter it is used
instead. It is still not a signed native installer: Python 3.10+ must
already be present, and there is no auto-update — a new version is a
new file.

Building is deterministic: entries are sorted, timestamps are fixed at
the zip epoch, and only an allowlist enters the archive (the
``cypherlibrary`` package's ``.py`` files, a generated ``__main__.py``
entry point equivalent to the ``cypherlibrary`` console script, and
``LICENSE``). Tests, caches, ``.egg-info``, ``.git``, shelf data, and
keys cannot enter it, and a symlinked package file refuses the build.
The same tree builds byte-identical output, so a downloaded ``.pyz``
can be checked by rebuilding it and comparing the SHA-256 printed
here. Signing that checksum remains an operator step outside this
script, as with the source archive (docs/RELEASE.md).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import zipfile
from pathlib import Path

ENTRY_POINT = '''\
"""CypherLibrary single-file entry point (the console script, zipped)."""

from cypherlibrary.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
'''

SHEBANG = b"#!/usr/bin/env python3\n"
FIXED_DATE = (1980, 1, 1, 0, 0, 0)  # the zip epoch; builds must not embed mtimes


class ZipappError(Exception):
    """The single-file app cannot be built from this tree."""


def collect_entries(source: Path) -> list[tuple[str, bytes]]:
    """The (archive name, bytes) allowlist, sorted by archive name."""
    package = source / "cypherlibrary"
    if not (package / "cli.py").is_file():
        raise ZipappError(f"no cypherlibrary package under {source}")
    entries: dict[str, bytes] = {"__main__.py": ENTRY_POINT.encode("utf-8")}
    license_file = source / "LICENSE"
    if license_file.is_symlink() or not license_file.is_file():
        raise ZipappError("LICENSE is missing or a symlink; refusing to build")
    entries["LICENSE"] = license_file.read_bytes()
    for path in sorted(package.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            raise ZipappError(f"symlinked package file refuses the build: {path}")
        entries[path.relative_to(source).as_posix()] = path.read_bytes()
    return sorted(entries.items())


def build_zipapp(source: Path, output: Path) -> tuple[int, int, str]:
    """Write the .pyz; return (file count, size in bytes, sha256 hex)."""
    entries = collect_entries(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    try:
        with open(temporary, "wb") as raw:
            raw.write(SHEBANG)
            with zipfile.ZipFile(
                raw, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
            ) as archive:
                for name, data in entries:
                    info = zipfile.ZipInfo(name, date_time=FIXED_DATE)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.create_system = 3  # Unix, so external_attr means mode
                    info.external_attr = 0o644 << 16
                    archive.writestr(info, data)
        os.replace(temporary, output)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    output.chmod(0o755)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    return len(entries), output.stat().st_size, digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build cypherlibrary.pyz, the single-file app."
    )
    parser.add_argument(
        "output", nargs="?", default="dist/cypherlibrary.pyz",
        help="where to write the .pyz (default: dist/cypherlibrary.pyz)",
    )
    parser.add_argument(
        "--source", default=str(Path(__file__).resolve().parent.parent),
        help="project checkout to build from (default: this checkout)",
    )
    args = parser.parse_args(argv)
    try:
        files, size, digest = build_zipapp(Path(args.source), Path(args.output))
    except ZipappError as exc:
        print(f"build refused: {exc}", file=sys.stderr)
        return 1
    print(f"built {args.output}")
    print(f"  {files} files, {size} bytes")
    print(f"  sha256 {digest}")
    print("  run it with: python3 " + args.output + " --help")
    print("  unsigned: sign the checksum outside this script before "
          "publishing (docs/RELEASE.md)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
