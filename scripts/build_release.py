#!/usr/bin/env python3
"""Build or verify a reproducible CypherLibrary release archive.

Usage:
    python scripts/build_release.py build [source-dir] [out-dir]
    python scripts/build_release.py verify <archive.tar.gz> [archive.sha256]

Building is deterministic: the same tree always produces identical
bytes, so a downloader can rebuild from a checkout and compare hashes.
Signing the .sha256 file is an operator step done outside this script;
no signing key belongs in the repository. See docs/RELEASE.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary.release import ReleaseError, build_release, verify_release


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("build", "verify"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    if argv[0] == "build":
        source = argv[1] if len(argv) > 1 else "."
        out = argv[2] if len(argv) > 2 else "dist"
        try:
            report = build_release(source, out)
        except ReleaseError as exc:
            print(f"build refused: {exc}", file=sys.stderr)
            return 1
        print(f"built {report.archive}")
        print(f"  version {report.version}, {report.files} files")
        print(f"  sha256 {report.archive_sha256}")
        print(f"  checksum file {report.checksum_file}")
        print("  unsigned: sign the checksum file outside this script "
              "before publishing (docs/RELEASE.md)")
        return 0
    if len(argv) < 2:
        print("verify needs an archive path", file=sys.stderr)
        return 2
    report = verify_release(argv[1], argv[2] if len(argv) > 2 else None)
    if report.ok:
        print(f"OK: cypherlibrary {report.version}, "
              f"{report.files} files match SHA256SUMS")
        return 0
    print("verification FAILED:", file=sys.stderr)
    for problem in report.problems:
        print(f"  - {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
