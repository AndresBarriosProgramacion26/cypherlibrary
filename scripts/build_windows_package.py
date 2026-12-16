#!/usr/bin/env python3
"""Build or verify the unsigned CypherLibrary Windows package (.zip).

Usage:
    python scripts/build_windows_package.py build [source-dir] [out-dir]
    python scripts/build_windows_package.py verify <package.zip> \
        [package.zip.sha256] [source-dir]

Building is deterministic and standard-library only: the same tree
plus the pinned Python embeddable zip always produces identical
bytes, so a downloader can rebuild from a checkout and compare
hashes. The package bundles that interpreter (fetched from
python.org and verified against its pinned SHA-256, cached outside
the repo; CYPHERLIBRARY_PYTHON_EMBED_ZIP names a local copy), so
double-click works with no Python installed. The package is
unsigned — SmartScreen may warn on first launch, and signing is
optional post-v1.0 polish (docs/RELEASE.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary.winpackage import (
    WindowsPackageError,
    build_windows_package,
    verify_windows_package,
)


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("build", "verify"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    if argv[0] == "build":
        source = argv[1] if len(argv) > 1 else "."
        out = argv[2] if len(argv) > 2 else "dist"
        try:
            report = build_windows_package(source, out)
        except WindowsPackageError as exc:
            print(f"build refused: {exc}", file=sys.stderr)
            return 1
        print(f"built {report.package}")
        print(f"  version {report.version}, {report.files} package files")
        from cypherlibrary.winpackage import EMBED_PYTHON_VERSION
        print(f"  bundled Python {EMBED_PYTHON_VERSION} (amd64), "
              "no Python install needed")
        print(f"  sha256 {report.package_sha256}")
        print(f"  checksum file {report.checksum_file}")
        print("  unsigned: SmartScreen may warn on first launch; "
              "signing is optional post-v1.0 polish (docs/RELEASE.md)")
        return 0
    if len(argv) < 2:
        print("verify needs a package path", file=sys.stderr)
        return 2
    report = verify_windows_package(
        argv[1],
        argv[2] if len(argv) > 2 else None,
        argv[3] if len(argv) > 3 else None,
    )
    if report.ok:
        print(f"OK: CypherLibrary {report.version} Windows package, "
              f"{report.files} package files match the expected layout")
        return 0
    print("verification FAILED:", file=sys.stderr)
    for problem in report.problems:
        print(f"  - {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
