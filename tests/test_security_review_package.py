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


def test_hole_punching_is_not_claimed_absent_while_it_exists():
    # The known-limits bullet once said "there is no hole
    # punching" after the probe, integrated transport, signed
    # invites, and rendezvous had all shipped and were described
    # elsewhere in this same document. While those modules
    # exist, the package must describe the slice and its honest
    # limits instead of denying it.
    for module in ("holepunch.py", "punchtransport.py",
                   "punchinvite.py", "rendezvous.py"):
        assert (ROOT / "cypherlibrary" / module).is_file()
    flat = " ".join(DOC.split()).lower()
    assert "there is no hole punching" not in flat
    assert "no hole punching" not in flat
    known_limits = flat.split("## known limits", 1)[1]
    for phrase in ("punch-probe", "punch-serve", "punch-sync",
                   "signed punch invites",
                   "rendezvous introductions",
                   "endpoint-dependent (symmetric)",
                   "carrier-grade nat may still defeat it",
                   "neither anonymity nor encryption"):
        assert phrase in known_limits, (
            f"hole-punching limit not stated: {phrase}"
        )


def test_classics_check_and_publish_are_in_the_package():
    # `commons classics --check` and `--publish` shipped after
    # the classics invariant row was written; the row must keep
    # covering all three modes and citing their tests.
    rows = [line for line in DOC.splitlines()
            if line.startswith("| The curated classics list")]
    assert len(rows) == 1
    row = rows[0]
    for phrase in ("commons classics --check",
                   "commons classics --publish",
                   "only the held matches",
                   "idempotent",
                   "test_classics.py",
                   "test_classics_check.py",
                   "test_classics_publish.py"):
        assert phrase in row, f"classics row missing: {phrase}"


def test_network_exposure_scope_names_rendezvous_and_reflexive():
    # Operator actions that change network exposure must stay
    # in scope as they ship; these were missing while their
    # invariant row already existed.
    scope = DOC.split("Module inventory", 1)[0]
    for command in ("reflexive-address", "rendezvous-serve",
                    "rendezvous-announce", "rendezvous-introduce",
                    "rendezvous-fetch", "rendezvous-lookup"):
        assert f"`{command}`" in scope, (
            f"operator action not in scope: {command}"
        )
