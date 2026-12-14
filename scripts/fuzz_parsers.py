"""Mutation-fuzz the selected hostile-input parsers; exit 1 on any crash.

Deterministic: the same --seed always produces the same mutations, so
a failure reproduces exactly. See cypherlibrary/fuzzing.py and
docs/SECURITY_REVIEW.md. Run:

    .venv/bin/python scripts/fuzz_parsers.py [--seed N] [--iterations N]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary.fuzzing import run_fuzz


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--iterations", type=int, default=2000,
                        help="mutations per parser (default 2000)")
    args = parser.parse_args()
    report = run_fuzz(seed=args.seed, iterations=args.iterations)
    if report.ok:
        print(f"fuzz OK: seed={report.seed} "
              f"iterations={report.iterations} per parser, "
              f"{report.coverage_lines} package lines reached, "
              f"corpus of {report.corpus_size} kept inputs, "
              "every refusal was the documented error")
        return 0
    for failure in report.failures:
        print(f"FAIL {failure.target}: {failure.error}")
        if failure.sample:
            print(f"  sample ({len(failure.sample)} bytes): "
                  f"{failure.sample[:200]!r}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
