"""Bad-days drills: rehearse mass node loss and key compromise.

``doctor``, ``backup``/``restore``, and ``repair`` cover one shelf
having a bad day. The other two bad days are network-shaped: most
shelves holding a work vanish at once, and a curator key leaks.
Both behaviours existed as mechanisms (replication, replication
health, signed revocation) and as scattered unit tests, but nothing
ran the whole story end to end and said, step by step, whether the
library actually did what the docs promise. That is what a drill
is: a rehearsal an operator (or a release check) can run any time,
whose failure is a finding, not a surprise during the real event.

Two scenarios, each built from scratch in a temporary directory
with small synthetic works written for the drill, syncing only
in-process — nothing dials the network, and the operator's real
shelf is never opened, read, or created. Temporary directories are
removed even when a step fails.

- ``mass-node-loss``: an origin publishes works and a collection,
  several shelves replicate them, then the origin and most shelves
  are deleted. A fresh reader syncing only from the one survivor
  must retrieve byte-identical, hash-verified works, and
  replication health must flag the works at-risk rather than
  comforting anyone. A total-loss sub-case keeps a work whose every
  holder is gone: its catalog record may survive, but the bytes
  must be honestly unavailable — ``get`` fails, health says
  orphan, and syncing from shelves that lack it conjures nothing.
  "Uncensorable" was never absolute: if no node keeps a work, it
  disappears, and the drill asserts the software says so.
- ``key-compromise``: a curator publishes a legitimate work, a
  thief holding the leaked key signs junk that reaches and pins on
  another shelf, and the owner revokes the key naming a successor.
  The revocation must propagate by sync and by catalog bundle,
  purge the junk (and, exactly as documented, everything else that
  key signed), refuse the dead key's material thereafter, leave
  other curators' records and already-pinned bytes as the
  documented semantics say, let the successor publish material
  that syncs, and refuse new signing with the dead key.

Honest limits. This is an in-process simulation on one machine:
it proves the mechanisms compose, not that a real network of
volunteers exists, that real shelves are reachable, or that
anyone's copies are independent. The drill identities are derived
from public fixed seeds so runs are deterministic — they are
throwaway rehearsal keys, never usable as real curator keys.
Health counts sources a shelf has seen serving, so a lost shelf
keeps counting until its sighting expires; the drill asserts the
at-risk flag, not knowledge of the loss itself.
"""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .bundle import export_bundle, import_bundle
from .identity import Identity
from .keystatements import revoke_statement, rotate_statement
from .node import Node
from .work import IntegrityError

SCENARIO_MASS_NODE_LOSS = "mass-node-loss"
SCENARIO_KEY_COMPROMISE = "key-compromise"
KNOWN_SCENARIOS = (SCENARIO_MASS_NODE_LOSS, SCENARIO_KEY_COMPROMISE)

# Synthetic works written for the drills. Small on purpose (with a
# small chunk size, so chunking is still exercised): a drill that
# takes minutes is a drill nobody runs.
_CHUNK_SIZE = 128
_WORK_ONE = (
    b"Drill work one, written for the mass-node-loss rehearsal.\n"
    b"A copy kept by one surviving shelf is still a copy.\n" * 8
)
_WORK_TWO = (
    b"Drill work two, also written for the rehearsal.\n"
    b"Replication is the whole answer to a shelf going dark.\n" * 8
)
_WORK_RARE = (
    b"Drill work that only the origin ever held.\n"
    b"When every holder is gone, the catalog remembers and the\n"
    b"bytes do not come back. The software must say so.\n" * 4
)
_WORK_LEGITIMATE = (
    b"A legitimate drill work, published before the key leaked.\n" * 8
)
_WORK_JUNK = (
    b"Junk signed with a leaked curator key during the drill.\n" * 8
)
_WORK_SUCCESSOR = (
    b"The successor curator's first drill work after revocation.\n" * 8
)


@dataclass
class DrillStep:
    """One checked assertion in a scenario, pass or fail."""

    name: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "passed": self.passed,
                "detail": self.detail}


@dataclass
class DrillResult:
    """One scenario's steps. Passed only if every step passed."""

    scenario: str
    title: str
    steps: list[DrillStep] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.steps) and all(step.passed for step in self.steps)

    def to_dict(self) -> dict:
        return {
            "scenario": self.scenario,
            "title": self.title,
            "passed": self.passed,
            "steps": [step.to_dict() for step in self.steps],
        }


@dataclass
class DrillReport:
    """Every scenario run, in run order."""

    results: list[DrillResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.results) and all(
            result.passed for result in self.results)

    @property
    def exit_code(self) -> int:
        return 0 if self.passed else 1

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "scenarios": [result.to_dict() for result in self.results],
        }


class _Checker:
    """Records steps for one scenario instead of raising at the
    first failure: a drill report should show every step that ran,
    so one broken promise does not hide the state of the rest."""

    def __init__(self, result: DrillResult) -> None:
        self.result = result

    def check(self, name: str, condition: bool, detail: str = "") -> bool:
        passed = bool(condition)
        self.result.steps.append(DrillStep(name, passed, detail))
        return passed

    def check_raises(self, name: str, error_types, action,
                     detail: str = "") -> bool:
        try:
            action()
        except error_types:
            return self.check(name, True, detail)
        except Exception as error:  # wrong failure is still a failure
            return self.check(
                name, False,
                f"raised {type(error).__name__} instead: {error}")
        return self.check(name, False, "did not raise; no fake success")


def _identity(label: str) -> Identity:
    """A deterministic throwaway drill identity. The seed is public
    by construction, so these keys must never sign anything real."""
    seed = hashlib.sha256(f"cypherlibrary-drill:{label}".encode()).digest()
    return Identity.from_seed(seed)


def _health_row(node: Node, work_id: str) -> dict | None:
    for row in node.replication_health():
        if row["work_id"] == work_id:
            return row
    return None


def _run_scenario(result: DrillResult, body) -> DrillResult:
    """Run one scenario in a fresh temporary directory, removed
    afterwards even when the body raises; an unexpected error is a
    failed step, never a traceback out of the drill."""
    checker = _Checker(result)
    with tempfile.TemporaryDirectory(
            prefix="cypherlibrary-drill-") as temporary:
        root = Path(temporary)
        try:
            body(checker, root)
        except Exception as error:
            checker.check(
                "scenario ran without an unexpected error", False,
                f"{type(error).__name__}: {error}")
    checker.check(
        "temporary drill shelves were cleaned up",
        not root.exists(),
        "nothing the drill built is left behind")
    return result


def _mass_node_loss(checker: _Checker, root: Path) -> None:
    curator = _identity("mass-loss-curator")
    origin = Node("drill-origin", path=root / "origin")
    first = origin.add_work(
        _WORK_ONE, curator, title="Drill Work One", format="txt",
        license="Original drill text, free to copy",
        provenance="Written for the CypherLibrary bad-days drill",
        chunk_size=_CHUNK_SIZE)
    second = origin.add_work(
        _WORK_TWO, curator, title="Drill Work Two", format="txt",
        license="Original drill text, free to copy",
        provenance="Written for the CypherLibrary bad-days drill",
        chunk_size=_CHUNK_SIZE)
    collection = origin.publish_collection(
        curator, "Drill shelf",
        [first.work_id, second.work_id],
        "Works the drill replicates before the loss.")

    shelves = [Node(f"drill-shelf-{index}", path=root / f"shelf-{index}")
               for index in range(1, 5)]
    for shelf in shelves:
        shelf.sync_from(origin)
    checker.check(
        "origin published two works and a collection, replicated to "
        "four shelves",
        all(shelf.has_work(first.work_id)
            and shelf.has_work(second.work_id)
            and collection.collection_id in shelf.collections
            for shelf in shelves),
        "every shelf holds both works complete before the loss")

    # The total-loss sub-case is set up before the loss: a work only
    # the origin holds, whose catalog record (not bytes) reaches a
    # witness shelf by bundle, the sneakernet path.
    rare = origin.add_work(
        _WORK_RARE, curator, title="Drill Work With One Holder",
        format="txt", license="Original drill text, free to copy",
        provenance="Written for the CypherLibrary bad-days drill",
        chunk_size=_CHUNK_SIZE)
    witness = Node("drill-witness", path=root / "witness")
    import_bundle(witness, export_bundle(origin))
    checker.check(
        "witness learned the one-holder work's catalog record only",
        bool(witness.search("One Holder"))
        and not witness.has_work(rare.work_id),
        "a bundle carries records and manifests, never work bytes")

    survivor = shelves[0]
    lost = [origin, *shelves[1:]]
    lost_paths = [node.path for node in lost]
    for node in lost:
        shutil.rmtree(node.path)
    del origin, shelves, lost
    checker.check(
        "origin and three of four shelves are lost",
        all(not path.exists() for path in lost_paths)
        and survivor.path.exists(),
        "their directories are deleted; only the survivor remains")

    reader = Node("drill-reader", path=root / "reader")
    reader.sync_from(survivor)
    checker.check(
        "fresh reader syncing only from the survivor retrieves both "
        "works byte-identical and verified",
        reader.get_work(first.work_id) == _WORK_ONE
        and reader.get_work(second.work_id) == _WORK_TWO
        and collection.collection_id in reader.collections,
        "the collection and both works outlived the origin")
    checker.check(
        "reader finds the works by local search after the loss",
        {record.work_id for record in reader.search("Drill Work")}
        >= {first.work_id, second.work_id},
        "the replicated catalog still answers without the origin")

    for label, node in (("survivor", survivor), ("reader", reader)):
        rows = [_health_row(node, work_id)
                for work_id in (first.work_id, second.work_id)]
        checker.check(
            f"replication health on the {label} flags both works "
            "at-risk, not safe",
            all(row is not None and row["status"] == "at-risk"
                and row["held_here"] for row in rows),
            "known copies are below the default minimum of three; "
            "health counts sources seen serving, so a lost shelf "
            "keeps counting until its sighting expires")

    # Total loss: every holder of the rare work is gone. The record
    # survives on the witness; the bytes must not pretend to.
    checker.check_raises(
        "total loss: retrieving the one-holder work fails honestly",
        (KeyError, IntegrityError),
        lambda: witness.get_work(rare.work_id),
        "catalog-only is not a copy; get raises instead of "
        "returning something")
    row = _health_row(witness, rare.work_id)
    checker.check(
        "total loss: health reports the one-holder work as an orphan",
        row is not None and row["status"] == "orphan"
        and row["known_copies"] == 0 and not row["held_here"],
        "no known copy anywhere, including here")
    witness.sync_from(survivor)
    witness.sync_from(reader)
    row = _health_row(witness, rare.work_id)
    checker.check(
        "total loss: syncing from shelves that lack the work "
        "conjures no bytes",
        not witness.has_work(rare.work_id)
        and bool(witness.search("One Holder"))
        and row is not None and row["status"] == "orphan",
        "the record remains searchable and the work remains gone; "
        "if no node keeps a work, it disappears")


def _key_compromise(checker: _Checker, root: Path) -> None:
    curator = _identity("compromised-curator")
    successor = _identity("successor-curator")
    honest = _identity("honest-curator")

    origin = Node("drill-origin", path=root / "origin")
    legitimate = origin.add_work(
        _WORK_LEGITIMATE, curator, title="Drill Legitimate Work",
        format="txt", license="Original drill text, free to copy",
        provenance="Written for the CypherLibrary bad-days drill",
        chunk_size=_CHUNK_SIZE)
    # Another curator catalogues the same bytes: revocation must
    # leave their record (and the pinned bytes) alone.
    origin.add_work(
        _WORK_LEGITIMATE, honest, title="Drill Legitimate Work",
        format="txt", license="Original drill text, free to copy",
        provenance="Written for the CypherLibrary bad-days drill",
        chunk_size=_CHUNK_SIZE)

    victim = Node("drill-victim", path=root / "victim")
    victim.sync_from(origin)
    checker.check(
        "curator published a legitimate work and a shelf pinned it",
        victim.has_work(legitimate.work_id)
        and victim.get_work(legitimate.work_id) == _WORK_LEGITIMATE,
        "before the leak, the shelf holds the work verified")

    # The thief holds the very same key: that is what a leak means,
    # and shelves cannot tell thief from owner by signature.
    thief = Node("drill-thief", path=root / "thief")
    junk = thief.add_work(
        _WORK_JUNK, curator, title="Drill Junk Work", format="txt",
        chunk_size=_CHUNK_SIZE)
    junk_collection = thief.publish_collection(
        curator, "Drill junk shelf", [junk.work_id])
    victim.sync_from(thief)
    checker.check(
        "junk signed with the leaked key reached and pinned on the "
        "shelf",
        victim.has_work(junk.work_id)
        and bool(victim.search("Drill Junk"))
        and junk_collection.collection_id in victim.collections,
        "the signature verifies, so ingest accepts it; that is "
        "the compromise")

    # A second shelf holding the junk, to prove the bundle path.
    bundle_victim = Node("drill-bundle-victim",
                         path=root / "bundle-victim")
    bundle_victim.sync_from(thief)
    bundle_victim.sync_from(origin)

    statement = revoke_statement(
        curator, successor=successor.public_key_hex,
        reason="drill: curator key leaked")
    report = origin.add_key_statement(statement)
    checker.check(
        "owner revoked the leaked key, naming a successor",
        report["accepted"]
        and origin.key_statement_for(
            curator.public_key_hex).successor
        == successor.public_key_hex,
        "the statement is signed by the compromised key itself; "
        "whoever holds it could sign one, first to arrive wins")

    sync_report = victim.sync_from(origin)
    checker.check(
        "revocation propagated to the shelf holding the junk by sync",
        sync_report["key_statements"] == 1
        and victim.key_statement_for(curator.public_key_hex)
        is not None,
        "key statements gossip like records do")
    checker.check(
        "junk record and collection were purged from that shelf",
        not victim.search("Drill Junk")
        and junk_collection.collection_id not in victim.collections
        and all(record.curator != curator.public_key_hex
                for record in victim.records.values()),
        "revocation purges everything the dead key signed, "
        "legitimate records included — it cannot tell them apart")
    checker.check(
        "other curator's record and pinned legitimate bytes survive "
        "exactly as documented",
        victim.get_work(legitimate.work_id) == _WORK_LEGITIMATE
        and [record.curator for record in
             victim.records_for(legitimate.work_id)]
        == [honest.public_key_hex],
        "the honest record remains and the verified bytes stay "
        "pinned; unpin is what prunes bytes")
    checker.check(
        "already-pinned junk bytes stay pinned until unpinned",
        victim.has_work(junk.work_id) and junk.work_id in victim.pinned,
        "documented semantics: revocation removes the catalog "
        "material and stops re-serving it; it does not delete "
        "hash-verified bytes from a volunteer's disk")

    bundle_report = import_bundle(bundle_victim, export_bundle(origin))
    checker.check(
        "revocation also propagated by catalog bundle and purged "
        "the junk there",
        bundle_report["key_statements"] == 1
        and not bundle_victim.search("Drill Junk")
        and bundle_victim.get_work(legitimate.work_id)
        == _WORK_LEGITIMATE,
        "the sneakernet path applies statements before records")

    refused = victim.sync_from(thief)
    checker.check(
        "the dead key's material is refused thereafter",
        refused["records"] == 0 and refused["rejected"] >= 1
        and not victim.search("Drill Junk"),
        "the thief shelf still offers the junk; the shelf that "
        "learned the revocation refuses it every time")

    successor_shelf = Node("drill-successor", path=root / "successor")
    new_work = successor_shelf.add_work(
        _WORK_SUCCESSOR, successor, title="Drill Successor Work",
        format="txt", license="Original drill text, free to copy",
        provenance="Written for the CypherLibrary bad-days drill",
        chunk_size=_CHUNK_SIZE)
    victim.sync_from(successor_shelf)
    checker.check(
        "successor key can publish new material that syncs",
        victim.get_work(new_work.work_id) == _WORK_SUCCESSOR
        and bool(victim.search("Drill Successor")),
        "followers move to the successor named in the revocation")

    checker.check_raises(
        "signing with the dead key is refused",
        ValueError,
        lambda: victim.add_work(
            b"more junk\n", curator, title="Drill Late Junk",
            format="txt"),
        "a shelf that learned the revocation refuses to sign "
        "with the revoked key instead of publishing into the void")
    checker.check(
        "revocation is terminal: a later rotation cannot revive "
        "the key",
        not victim.add_key_statement(rotate_statement(
            curator, successor.public_key_hex))["accepted"]
        and victim.key_statement_for(
            curator.public_key_hex).kind == "revoke",
        "otherwise whoever leaked the key could rotate it back "
        "to life")


_SCENARIOS = {
    SCENARIO_MASS_NODE_LOSS: (
        "Mass node loss", _mass_node_loss),
    SCENARIO_KEY_COMPROMISE: (
        "Curator key compromise", _key_compromise),
}


def run_drills(scenarios: list[str] | tuple[str, ...] | None = None,
               ) -> DrillReport:
    """Run the named bad-days drills (default: both, in order).

    Everything happens in temporary directories with synthetic
    content and in-process sync only; no shelf of the operator's
    is opened and nothing dials the network. Raises ValueError for
    an unknown scenario name, before running anything.
    """
    names = list(KNOWN_SCENARIOS if scenarios is None else scenarios)
    unknown = [name for name in names if name not in _SCENARIOS]
    if unknown or not names:
        raise ValueError(
            "unknown drill scenario(s): "
            + (", ".join(unknown) if unknown else "(none given)")
            + "; known: " + ", ".join(KNOWN_SCENARIOS))
    report = DrillReport()
    for name in names:
        title, body = _SCENARIOS[name]
        report.results.append(
            _run_scenario(DrillResult(scenario=name, title=title), body))
    return report


def format_drill_report(report: DrillReport) -> str:
    """The human-readable drill report: every step, pass or fail,
    with the honest limit stated at the end either way."""
    lines = ["CypherLibrary bad-days drills "
             "(temporary shelves, synthetic works, no network; "
             "your shelf is not touched)"]
    for result in report.results:
        lines.append("")
        lines.append(f"{result.title} [{result.scenario}]")
        for step in result.steps:
            mark = "PASS" if step.passed else "FAIL"
            lines.append(f"  {mark}  {step.name}")
            if step.detail:
                lines.append(f"        {step.detail}")
        lines.append(
            f"  -> {'passed' if result.passed else 'FAILED'}: "
            f"{sum(step.passed for step in result.steps)}/"
            f"{len(result.steps)} steps")
    lines.append("")
    if report.passed:
        lines.append("All drills passed.")
    else:
        lines.append("DRILLS FAILED — a step above did not do what "
                     "the docs promise; treat it as a finding.")
    lines.append(
        "A drill is an in-process rehearsal on this machine: it "
        "proves the mechanisms compose, not that a living network "
        "of independent shelves exists. If no node keeps a work, "
        "it disappears — the total-loss step asserts the software "
        "says so instead of faking success.")
    return "\n".join(lines)
