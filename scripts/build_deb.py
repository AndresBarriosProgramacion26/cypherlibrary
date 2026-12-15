#!/usr/bin/env python3
"""Build or verify the unsigned CypherLibrary native package (.deb).

Usage:
    python scripts/build_deb.py build [source-dir] [out-dir]
    python scripts/build_deb.py verify <package.deb> [package.deb.sha256]

Building is deterministic and standard-library only: the same tree
always produces identical bytes, so a downloader can rebuild from a
checkout and compare hashes. The package is unsigned — signing, and
the certificates it needs, remain a maintainer decision outside this
script (docs/RELEASE.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary.debpackage import DebError, build_deb, verify_deb


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("build", "verify"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    if argv[0] == "build":
        source = argv[1] if len(argv) > 1 else "."
        out = argv[2] if len(argv) > 2 else "dist"
        try:
            report = build_deb(source, out)
        except DebError as exc:
            print(f"build refused: {exc}", file=sys.stderr)
            return 1
        print(f"built {report.package}")
        print(f"  version {report.version}, {report.files} installed files")
        print(f"  sha256 {report.package_sha256}")
        print(f"  checksum file {report.checksum_file}")
        print("  unsigned: no package signature is created here; "
              "signing is a maintainer decision (docs/RELEASE.md)")
        return 0
    if len(argv) < 2:
        print("verify needs a package path", file=sys.stderr)
        return 2
    report = verify_deb(argv[1], argv[2] if len(argv) > 2 else None)
    if report.ok:
        print(f"OK: cypherlibrary {report.version}, "
              f"{report.files} installed files match md5sums")
        return 0
    print("verification FAILED:", file=sys.stderr)
    for problem in report.problems:
        print(f"  - {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
