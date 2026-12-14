"""The security-review package must not silently rot.

docs/SECURITY_REVIEW.md claims invariants and cites the tests
proving each. A reviewer's pass (2026-12-14) found the citations
had drifted from the code — a fuzz-coverage claim wider than the
fuzzer, modules and surfaces missing from the scope, a reporting
process that contradicted SECURITY.md. These tests pin the
mechanically checkable parts: every cited test file/script/link
exists, every invariant row cites a test, every package module
and every fuzz target is named in the document, and the numbers
it states match the constants in the code. They cannot judge
whether a claim is honest — that still takes a reviewer — but
they make the common drift fail loudly.
"""

import re
from pathlib import Path

from cypherlibrary import fuzzing
from cypherlibrary.statefile import MAX_JSON_DEPTH

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "docs" / "SECURITY_REVIEW.md").read_text(encoding="utf-8")


def test_every_cited_test_file_exists_and_has_tests():
    cited = set(re.findall(r"`(?:tests/)?(test_\w+\.py)`", DOC))
    assert cited, "the package cites no test files"
    for name in sorted(cited):
        path = ROOT / "tests" / name
        assert path.is_file(), f"cited test file missing: {name}"
        body = path.read_text(encoding="utf-8")
        assert re.search(r"^\s*def test_", body, re.M), (
            f"cited test file has no tests: {name}"
        )


def test_every_cited_script_and_doc_link_exists():
    for name in sorted(set(re.findall(r"`(scripts/\w+\.py)`", DOC))):
        assert (ROOT / name).is_file(), f"cited script missing: {name}"
    for link in re.findall(r"\]\(([^)]+)\)", DOC):
        if "://" in link:
            continue
        assert (ROOT / "docs" / link).resolve().is_file(), (
            f"dead link in SECURITY_REVIEW.md: {link}"
        )


def test_every_invariant_row_cites_a_test_file():
    rows = [
        line for line in DOC.splitlines()
        if line.startswith("|") and "---" not in line
        and "Invariant" not in line
    ]
    assert rows, "no invariant rows found"
    for row in rows:
        assert re.search(r"`(?:tests/)?test_\w+\.py`", row), (
            f"invariant row cites no test file: {row[:80]}..."
        )


def test_every_package_module_is_named_in_scope():
    modules = sorted(
        path.name for path in (ROOT / "cypherlibrary").glob("*.py")
    )
    assert modules
    for name in modules:
        assert f"`{name}`" in DOC, (
            f"module {name} is not named in SECURITY_REVIEW.md; "
            "add it to the scope inventory (and review it)"
        )


def test_every_fuzz_target_is_named():
    for name, _parser, _seed in fuzzing._BYTE_TARGETS:
        assert f"`{name}`" in DOC, f"fuzz target {name} not named"
    for cls in fuzzing._OBJECT_CLASSES:
        assert f"`{cls.__name__}`" in DOC, (
            f"fuzzed signed-object class {cls.__name__} not named"
        )
    for name in ("import_bundle", "parse_blocklist"):
        assert f"`{name}`" in DOC, f"fuzz target {name} not named"


def test_stated_numbers_match_the_code():
    assert f"nested past {MAX_JSON_DEPTH} levels" in DOC
    assert f"capped at {fuzzing.MAX_CORPUS_PER_PARSER} kept inputs" in DOC
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'requires-python = ">=([\d.]+)"', pyproject)
    assert match and f"Python {match.group(1)}+" in DOC


def test_known_overclaims_stay_out():
    # Phrases a reviewer's pass removed as wider than the code;
    # reintroducing one needs the code to have caught up first,
    # and this test updated in the same change.
    for phrase in (
        "every hostile-input parser",
        "Garbage input ends in the documented refusal, never",
        "it proves parsers refuse garbage",
    ):
        assert phrase not in DOC, f"overclaim back in the package: {phrase}"
    fuzzing_doc = (ROOT / "cypherlibrary" / "fuzzing.py").read_text(
        encoding="utf-8"
    )
    assert "every hostile-input parser" not in fuzzing_doc
