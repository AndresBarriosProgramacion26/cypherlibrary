"""Read-only shelf audit (v1.0 bad-days slice, first step).

Bit rot used to be invisible: flip a byte in a chunk and ``stats``
and ``list`` still looked fine (the corrupt chunk was silently
dropped at load); only ``get`` failed, calling the corrupt chunk
"missing". ``doctor`` audits the data directory directly — never
constructing a Node, which would create directories, rewrite
derived state, drop the very corruption under audit, or refuse to
start on a corrupt fail-closed file — and reports problems and
warnings with a suggested next step, changing nothing.
"""

import hashlib
import json
import os

from cypherlibrary import Identity, Node
from cypherlibrary.cli import main
from cypherlibrary.doctor import audit_shelf, format_report
from cypherlibrary.work import split_work

DATA = b"a small original work for the doctor tests\n" * 40


def make_shelf(tmp_path, data=DATA, title="Doctor Book"):
    shelf = tmp_path / "shelf"
    node = Node("shelf", path=shelf)
    record = node.add_work(data, Identity.generate(), title=title)
    return shelf, node, record


def chunk_files(shelf):
    return sorted((shelf / "chunks").iterdir())


def snapshot(shelf):
    return {
        str(path.relative_to(shelf)): (
            path.stat().st_size,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in sorted(shelf.rglob("*"))
        if path.is_file()
    }


def findings(report, check=None, severity=None):
    return [
        finding for finding in report.findings
        if (check is None or finding.check == check)
        and (severity is None or finding.severity == severity)
    ]


def test_healthy_shelf_is_ok(tmp_path):
    shelf, _, record = make_shelf(tmp_path)
    report = audit_shelf(shelf)
    assert report.ok and report.exit_code == 0
    assert report.findings == []
    assert report.summary["works_held_complete"] == 1
    assert report.summary["records"] == 1
    assert "OK" in format_report(report)
    assert main(["--data", str(shelf), "doctor"]) == 0


def test_corrupt_chunk_is_a_problem_not_a_silent_drop(tmp_path):
    shelf, _, record = make_shelf(tmp_path)
    chunk = chunk_files(shelf)[0]
    data = bytearray(chunk.read_bytes())
    data[0] ^= 0xFF
    chunk.write_bytes(bytes(data))
    report = audit_shelf(shelf)
    assert report.exit_code == 1
    problems = findings(report, "works", "problem")
    assert len(problems) == 1
    assert "corrupt" in problems[0].message
    assert record.work_id in problems[0].message
    assert "Doctor Book" in problems[0].message
    assert problems[0].suggestion  # a next step, not just a verdict
    assert report.summary["works_held_complete"] == 0
    assert report.summary["corrupt_chunks"] == 1
    assert main(["--data", str(shelf), "doctor"]) == 1


def test_missing_chunk_is_distinguished_from_corrupt(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    chunk_files(shelf)[0].unlink()
    report = audit_shelf(shelf)
    problems = findings(report, "works", "problem")
    assert len(problems) == 1
    assert "missing" in problems[0].message
    assert "corrupt" not in problems[0].message
    assert report.exit_code == 1


def test_manifest_that_does_not_assemble_is_a_problem(tmp_path):
    shelf, _, record = make_shelf(tmp_path)
    # Swap in a manifest for different bytes under this work's ID:
    # every chunk present and intact, assembly still wrong.
    other_manifest, other_chunks = split_work(b"other bytes" * 10)
    for chunk_id, data in other_chunks.items():
        (shelf / "chunks" / chunk_id).write_bytes(data)
    manifests = json.loads((shelf / "manifests.json").read_text())
    manifests[0]["size"] = other_manifest.size
    manifests[0]["chunk_size"] = other_manifest.chunk_size
    manifests[0]["chunk_ids"] = other_manifest.chunk_ids
    manifests[0]["merkle_root"] = other_manifest.merkle_root
    (shelf / "manifests.json").write_text(json.dumps(manifests))
    report = audit_shelf(shelf)
    problems = findings(report, "works", "problem")
    assert len(problems) == 1
    assert "do not hash to the work ID" in problems[0].message
    assert record.work_id in problems[0].message


def test_orphan_chunk_is_a_warning_and_exits_zero(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    orphan = b"leftover bytes no manifest references"
    (shelf / "chunks" / hashlib.sha256(orphan).hexdigest()).write_bytes(orphan)
    report = audit_shelf(shelf)
    assert report.ok and report.exit_code == 0  # warnings alone pass
    warnings = findings(report, "chunks", "warning")
    assert len(warnings) == 1
    assert str(len(orphan)) in warnings[0].message
    assert report.summary["orphan_chunks"] == 1
    assert report.summary["orphan_bytes"] == len(orphan)


def test_corrupt_state_file_is_reported_not_a_traceback(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    (shelf / "records.json").write_text("{not json", encoding="utf-8")
    (shelf / "trust.json").write_text("{also not json", encoding="utf-8")
    report = audit_shelf(shelf)  # must not raise
    assert report.exit_code == 1
    messages = " ".join(f.message for f in report.problems)
    assert "records.json" in messages
    assert "trust.json" in messages
    assert "refuses to start" in " ".join(
        f.suggestion for f in report.problems)
    # The held work itself still audits fine.
    assert report.summary["works_held_complete"] == 1


def test_malformed_record_entry_reported_and_node_survives(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    records = json.loads((shelf / "records.json").read_text())
    records.append({"bogus": 1})  # no work_id/title: from_dict raises
    records.append("not even an object")
    (shelf / "records.json").write_text(json.dumps(records))
    report = audit_shelf(shelf)
    assert any("2 malformed record" in f.message
               for f in findings(report, "catalog", "problem"))
    # Regression: loading the node used to crash with a TypeError
    # traceback on exactly this entry.
    node = Node("shelf", path=shelf)
    assert len(node.records) == 1


def test_tampered_record_signature_is_reported(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    records = json.loads((shelf / "records.json").read_text())
    records[0]["title"] = "Forged Title\x1b[2J"  # edit after signing
    (shelf / "records.json").write_text(json.dumps(records))
    report = audit_shelf(shelf)
    problems = findings(report, "catalog", "problem")
    assert len(problems) == 1
    assert "no longer verify" in problems[0].message
    # The hostile title reaches the terminal sanitized.
    assert "\x1b" not in format_report(report)


def test_doctor_mutates_nothing(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    # Corruption present, so a repair-happy audit would have work
    # it must refuse to do.
    chunk = chunk_files(shelf)[0]
    data = bytearray(chunk.read_bytes())
    data[0] ^= 0xFF
    chunk.write_bytes(bytes(data))
    (shelf / "records.json").write_text("{broken", encoding="utf-8")
    before = snapshot(shelf)
    assert main(["--data", str(shelf), "doctor"]) == 1
    assert main(["--data", str(shelf), "doctor", "--json"]) == 1
    assert snapshot(shelf) == before


def test_missing_shelf_is_a_problem_and_not_created(tmp_path):
    missing = tmp_path / "no-such-shelf"
    report = audit_shelf(missing)
    assert report.exit_code == 1
    assert "no shelf directory" in report.problems[0].message
    assert not missing.exists()  # the audit creates nothing
    assert main(["--data", str(missing), "doctor"]) == 1
    assert not missing.exists()


def test_pending_partial_counted_with_missing_chunks(tmp_path):
    shelf, node, record = make_shelf(tmp_path)
    # A second work, catalog + manifest known, one of two chunks here.
    big = b"x" * 300_000  # two chunks at the default size
    manifest, chunks = split_work(big)
    pending_record = Node("origin").add_work(
        big, Identity.generate(), title="Pending Book")
    records = json.loads((shelf / "records.json").read_text())
    records.append(pending_record.to_dict())
    (shelf / "records.json").write_text(json.dumps(records))
    (shelf / "pending.json").write_text(json.dumps([manifest.to_dict()]))
    first_chunk = manifest.chunk_ids[0]
    (shelf / "chunks" / first_chunk).write_bytes(chunks[first_chunk])
    report = audit_shelf(shelf)
    assert report.ok  # pending is normal resumable state
    assert report.summary["works_pending"] == 1
    row = report.summary["pending"][0]
    assert row["work_id"] == manifest.work_id
    assert row["chunks_have"] == 1 and row["chunks_missing"] == 1
    assert "still missing" in format_report(report)


def test_storage_budget_and_expired_announcements(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    report = audit_shelf(shelf, max_storage_bytes=10)
    warnings = findings(report, "storage", "warning")
    assert len(warnings) == 1 and "over the" in warnings[0].message
    assert report.exit_code == 0
    # An expired peer announcement is counted, not alarmed over.
    from cypherlibrary.peers import announce
    announcement = announce(Identity.generate(), "old-shelf",
                            ["http://peer.example:8788"], lifetime=60)
    (shelf / "peers.json").write_text(
        json.dumps([announcement.to_dict()]))
    report = audit_shelf(shelf, now=announcement.expires_at + 10)
    assert report.summary["peers_expired"] == 1
    assert report.summary["peers_fresh"] == 0
    assert report.ok


def test_pinned_work_without_manifest_is_a_problem(tmp_path):
    shelf, _, record = make_shelf(tmp_path)
    (shelf / "manifests.json").write_text("[]")
    report = audit_shelf(shelf)
    problems = findings(report, "works", "problem")
    assert any("pinned here but has no manifest" in f.message
               for f in problems)
    assert record.work_id in " ".join(f.message for f in problems)


def test_cli_json_and_world_readable_key(tmp_path, capsys):
    shelf, _, _ = make_shelf(tmp_path)
    key = shelf / "curator.key"
    key.write_text(Identity.generate().private_key_hex + "\n")
    if os.name == "posix":
        key.chmod(0o644)
    assert main(["--data", str(shelf), "doctor", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["summary"]["works_held_complete"] == 1
    if os.name == "posix":
        assert any("readable by other users" in f["message"]
                   for f in payload["findings"])
        assert payload["warnings"] == 1 and payload["problems"] == 0
