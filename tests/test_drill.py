"""Bad-days drills: mass node loss and curator key compromise.

The rule under test throughout: a drill rehearses on temporary
shelves of its own — synthetic works, in-process sync, nothing
dialed — and never opens, reads, or creates the operator's real
shelf. Both scenarios must pass step by step (structured results,
not just CLI text), including the honest negatives: a work whose
every holder is gone stays unavailable, and signing with a revoked
key is refused. A scenario that blows up is a failed step with the
temporary shelves still cleaned up, never a traceback.
"""

import hashlib
import json

import pytest

from cypherlibrary import Identity, Node, format_drill_report, run_drills
from cypherlibrary import drill as drill_module
from cypherlibrary.cli import main


def steps_by_name(result):
    return {step.name: step for step in result.steps}


def snapshot(shelf):
    return {
        str(path.relative_to(shelf)): hashlib.sha256(
            path.read_bytes()).hexdigest()
        for path in sorted(shelf.rglob("*")) if path.is_file()
    }


def test_both_drills_pass_end_to_end():
    report = run_drills()
    assert report.passed and report.exit_code == 0
    assert [result.scenario for result in report.results] == [
        "mass-node-loss", "key-compromise"]
    for result in report.results:
        assert result.passed
        assert result.steps
        assert all(step.passed for step in result.steps)
        # Cleanup is itself a checked step, not an assumption.
        assert result.steps[-1].name == (
            "temporary drill shelves were cleaned up")
    text = format_drill_report(report)
    assert "All drills passed." in text
    assert "not that a living network" in text


def test_mass_node_loss_steps_cover_survival_and_total_loss():
    (result,) = run_drills(["mass-node-loss"]).results
    steps = steps_by_name(result)
    assert steps[
        "fresh reader syncing only from the survivor retrieves both "
        "works byte-identical and verified"].passed
    assert steps[
        "replication health on the survivor flags both works "
        "at-risk, not safe"].passed
    assert steps[
        "replication health on the reader flags both works "
        "at-risk, not safe"].passed
    # The negative assertions: no fake success when nobody is left.
    assert steps[
        "total loss: retrieving the one-holder work fails "
        "honestly"].passed
    assert steps[
        "total loss: health reports the one-holder work as an "
        "orphan"].passed
    assert steps[
        "total loss: syncing from shelves that lack the work "
        "conjures no bytes"].passed


def test_key_compromise_steps_cover_purge_and_successor():
    (result,) = run_drills(["key-compromise"]).results
    steps = steps_by_name(result)
    assert steps[
        "junk signed with the leaked key reached and pinned on the "
        "shelf"].passed
    assert steps[
        "revocation propagated to the shelf holding the junk by "
        "sync"].passed
    assert steps[
        "revocation also propagated by catalog bundle and purged "
        "the junk there"].passed
    assert steps[
        "junk record and collection were purged from that "
        "shelf"].passed
    assert steps[
        "other curator's record and pinned legitimate bytes survive "
        "exactly as documented"].passed
    assert steps[
        "already-pinned junk bytes stay pinned until "
        "unpinned"].passed
    assert steps["the dead key's material is refused thereafter"].passed
    assert steps[
        "successor key can publish new material that syncs"].passed
    # The negative assertion: the dead key signs nothing new.
    assert steps["signing with the dead key is refused"].passed
    assert steps[
        "revocation is terminal: a later rotation cannot revive "
        "the key"].passed


def test_single_scenario_and_unknown_scenario():
    report = run_drills(["key-compromise"])
    assert [result.scenario for result in report.results] == [
        "key-compromise"]
    with pytest.raises(ValueError, match="unknown drill scenario"):
        run_drills(["meteor-strike"])
    with pytest.raises(ValueError, match="unknown drill scenario"):
        run_drills([])


def test_cli_drill_exit_code_and_json_shape(tmp_path, capsys):
    missing = tmp_path / "no-such-shelf"
    assert main(["--data", str(missing), "drill", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    assert [scenario["scenario"] for scenario in payload["scenarios"]] == [
        "mass-node-loss", "key-compromise"]
    for scenario in payload["scenarios"]:
        assert scenario["passed"] is True
        assert scenario["title"]
        for step in scenario["steps"]:
            assert set(step) == {"name", "passed", "detail"}
            assert step["passed"] is True
    # Dispatched before Node construction: --data was not created.
    assert not missing.exists()

    assert main(["--data", str(missing), "drill",
                 "mass-node-loss"]) == 0
    out = capsys.readouterr().out
    assert "Mass node loss" in out and "Curator key compromise" not in out
    assert not missing.exists()


def test_cli_drill_rejects_unknown_scenario(tmp_path):
    with pytest.raises(SystemExit) as raised:
        main(["--data", str(tmp_path / "shelf"), "drill", "bogus"])
    assert raised.value.code == 2
    assert not (tmp_path / "shelf").exists()


def test_drill_never_touches_the_real_shelf(tmp_path, capsys):
    shelf = tmp_path / "shelf"
    node = Node("real-shelf", path=shelf)
    node.add_work(b"the operator's own work\n" * 10,
                  Identity.generate(), title="Real Work")
    before = snapshot(shelf)
    assert main(["--data", str(shelf), "drill"]) == 0
    capsys.readouterr()
    assert snapshot(shelf) == before


def test_failed_scenario_reports_steps_and_still_cleans_up(monkeypatch):
    def exploding(checker, root):
        checker.check("a step before the failure", True)
        (root / "leftover").mkdir()
        raise RuntimeError("simulated drill failure")

    monkeypatch.setitem(
        drill_module._SCENARIOS, "mass-node-loss",
        ("Mass node loss", exploding))
    report = run_drills(["mass-node-loss"])
    assert not report.passed and report.exit_code == 1
    (result,) = report.results
    steps = steps_by_name(result)
    assert steps["a step before the failure"].passed
    failed = steps["scenario ran without an unexpected error"]
    assert not failed.passed
    assert "simulated drill failure" in failed.detail
    # Cleanup happened even though the scenario raised.
    assert steps["temporary drill shelves were cleaned up"].passed
    assert "DRILLS FAILED" in format_drill_report(report)
