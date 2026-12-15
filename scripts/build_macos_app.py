#!/usr/bin/env python3
"""Build or verify the unsigned CypherLibrary macOS app bundle (.zip).

Usage:
    python scripts/build_macos_app.py build [source-dir] [out-dir]
    python scripts/build_macos_app.py verify <package.zip> \
        [package.zip.sha256] [source-dir]

Building is deterministic and standard-library only: the same tree
always produces identical bytes, so a downloader can rebuild from a
checkout and compare hashes. The bundle is unsigned and not
notarized — signing, notarization, and the developer account and
certificates they need remain a maintainer decision outside this
script (docs/RELEASE.md). Python 3.10+ must already be installed on
the machine that opens the app; it is not bundled.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary.macospackage import (
    MacOSPackageError,
    build_macos_app,
    verify_macos_app,
)


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("build", "verify"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    if argv[0] == "build":
        source = argv[1] if len(argv) > 1 else "."
        out = argv[2] if len(argv) > 2 else "dist"
        try:
            report = build_macos_app(source, out)
        except MacOSPackageError as exc:
            print(f"build refused: {exc}", file=sys.stderr)
            return 1
        print(f"built {report.package}")
        print(f"  version {report.version}, {report.files} bundle files")
        print(f"  sha256 {report.package_sha256}")
        print(f"  checksum file {report.checksum_file}")
        print("  unsigned and not notarized: first launch will warn; "
              "signing is a maintainer decision (docs/RELEASE.md)")
        return 0
    if len(argv) < 2:
        print("verify needs a package path", file=sys.stderr)
        return 2
    report = verify_macos_app(
        argv[1],
        argv[2] if len(argv) > 2 else None,
        argv[3] if len(argv) > 3 else None,
    )
    if report.ok:
        print(f"OK: CypherLibrary {report.version} macOS bundle, "
              f"{report.files} bundle files match the expected layout")
        return 0
    print("verification FAILED:", file=sys.stderr)
    for problem in report.problems:
        print(f"  - {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
