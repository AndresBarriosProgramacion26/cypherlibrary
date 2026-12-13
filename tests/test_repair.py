"""Safe shelf repair (v1.0 bad-days slice).

Doctor only reports; repair is the narrow fix after it. The rule
under test throughout: only provably safe deletions/rewrites —
orphan chunks, chunks whose bytes no longer hash to their name,
state entries that fail parsing/signature/expiry, malformed pins —
and everything else (keys, fail-closed operator choices, manifests,
unparseable files, unknown files, symlinks) is reported and left
exactly as it was. Dry run by default; only --apply mutates.
"""

import hashlib
import json
import os

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.cli import main
from cypherlibrary.doctor import audit_shelf
from cypherlibrary.holders import HolderStatement
from cypherlibrary.peers import PeerAnnouncement
from cypherlibrary.repair import format_repair_report, repair_shelf
from cypherlibrary.work import split_work

DATA = b"a small original work for the repair tests\n" * 40


def make_shelf(tmp_path, data=DATA, title="Repair Book"):
    shelf = tmp_path / "shelf"
    node = Node("shelf", path=shelf)
    identity = Identity.generate()
    record = node.add_work(data, identity, title=title)
    return shelf, node, identity, record


def chunk_files(shelf):
    return sorted((shelf / "chunks").iterdir())


def snapshot(shelf):
    result = {}
    for path in sorted(shelf.rglob("*")):
        relative = str(path.relative_to(shelf))
        if path.is_symlink():
            result[relative] = ("symlink", os.readlink(path))
        elif path.is_file():
            result[relative] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    return result


def corrupt_first_chunk(shelf):
    chunk = chunk_files(shelf)[0]
    data = bytearray(chunk.read_bytes())
    data[0] ^= 0xFF
    chunk.write_bytes(bytes(data))
    return chunk


def add_orphan(shelf, data=b"leftover bytes no manifest references"):
    orphan = shelf / "chunks" / hashlib.sha256(data).hexdigest()
    orphan.write_bytes(data)
    return orphan


def read_json(shelf, filename):
    return json.loads((shelf / filename).read_text(encoding="utf-8"))


def write_json(shelf, filename, data):
    (shelf / filename).write_text(json.dumps(data), encoding="utf-8")


def test_healthy_shelf_nothing_to_repair(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    before = snapshot(shelf)
    for apply in (False, True):
        report = repair_shelf(shelf, apply=apply)
        assert report.exit_code == 0 and report.ok
        assert report.actions == 0
        assert report.unrepairable == [] and report.skipped == []
    assert "Nothing to repair" in format_repair_report(report)
    assert snapshot(shelf) == before
    assert main(["--data", str(shelf), "repair"]) == 0
    assert main(["--data", str(shelf), "repair", "--apply"]) == 0


def test_dry_run_reports_and_mutates_nothing(tmp_path):
    shelf, _, _, record = make_shelf(tmp_path)
    corrupt = corrupt_first_chunk(shelf)
    orphan = add_orphan(shelf)
    records = read_json(shelf, "records.json")
    records.append({"bogus": 1})
    write_json(shelf, "records.json", records)
    before = snapshot(shelf)

    report = repair_shelf(shelf)  # dry run is the default
    assert [c.chunk_id for c in report.corrupt_chunks] == [corrupt.name]
    assert report.corrupt_chunks[0].works == [
        {"work_id": record.work_id, "title": "Repair Book"}]
    assert [c.chunk_id for c in report.orphan_chunks] == [orphan.name]
    assert report.state_files[0].filename == "records.json"
    assert report.state_files[0].dropped == {"malformed": 1}
    # The corrupt chunk's work stays incomplete until a sync, so
    # an unrepairable problem remains and the exit code says so.
    assert report.exit_code == 1
    text = format_repair_report(report)
    assert "dry run; nothing was changed" in text
    assert "Run `backup` first" in text
    assert "doctor" in text
    assert snapshot(shelf) == before  # tree-hash proof: no mutation
    assert main(["--data", str(shelf), "repair"]) == 1
    assert snapshot(shelf) == before


def test_orphan_chunk_removed_only_with_apply(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    orphan = add_orphan(shelf)
    report = repair_shelf(shelf)
    assert len(report.orphan_chunks) == 1
    assert report.exit_code == 0  # only repairable damage found
    assert orphan.exists()

    report = repair_shelf(shelf, apply=True)
    assert report.orphan_chunks[0].done
    assert not orphan.exists()
    assert report.exit_code == 0
    assert audit_shelf(shelf).ok
    # Idempotent: a second apply has nothing to do.
    again = repair_shelf(shelf, apply=True)
    assert again.actions == 0 and again.exit_code == 0


def test_corrupt_chunk_removed_then_resync_completes_work(tmp_path):
    shelf, _, identity, record = make_shelf(tmp_path)
    corrupt = corrupt_first_chunk(shelf)
    kept_files = {name: (shelf / name).read_bytes() for name in
                  ("manifests.json", "pinned.json", "records.json")}

    report = repair_shelf(shelf, apply=True)
    assert [c.chunk_id for c in report.corrupt_chunks] == [corrupt.name]
    assert report.corrupt_chunks[0].done
    assert not corrupt.exists()
    # Manifest, pin, and catalog record stay exactly as they were.
    for name, content in kept_files.items():
        assert (shelf / name).read_bytes() == content
    # Doctor no longer reports corruption or orphans; the work is
    # honestly incomplete (missing chunk) until a sync.
    audit = audit_shelf(shelf)
    assert audit.summary["corrupt_chunks"] == 0
    assert audit.summary["orphan_chunks"] == 0
    messages = " ".join(f.message for f in audit.problems)
    assert "missing" in messages and "corrupt" not in messages

    # A node loads the repaired shelf and a sync from a peer that
    # holds the work re-fetches the deleted chunk.
    peer = Node("peer")
    peer.add_work(DATA, identity, title="Repair Book")
    node = Node("shelf", path=shelf)
    assert not node.has_work(record.work_id)
    node.sync_from(peer)
    assert node.has_work(record.work_id)
    assert node.get_work(record.work_id) == DATA
    assert audit_shelf(shelf).ok


def test_bad_state_entries_dropped_valid_kept(tmp_path):
    shelf, _, _, record = make_shelf(tmp_path)
    # A valid record carrying an unknown future field must survive
    # with its content intact.
    records = read_json(shelf, "records.json")
    records[0]["future_field"] = {"kept": True}
    forged = dict(records[0])
    forged["title"] = "Forged Title\x1b[2J"
    records += [{"bogus": 1}, "not an object", forged]
    write_json(shelf, "records.json", records)
    write_json(shelf, "collections.json", [{"bogus": 1}])

    now = 1_800_000_000
    fresh = PeerAnnouncement(
        name="fresh-shelf", addresses=["http://peer.example:8788"],
        created_at=now - 60, expires_at=now + 3600,
    ).sign_with(Identity.generate())
    expired = PeerAnnouncement(
        name="old-shelf", addresses=["http://peer.example:8788"],
        created_at=now - 7200, expires_at=now - 3600,
    ).sign_with(Identity.generate())
    future = PeerAnnouncement(
        name="future-shelf", addresses=["http://peer.example:8788"],
        created_at=now + 7200, expires_at=now + 10800,
    ).sign_with(Identity.generate())
    forged_peer = dict(fresh.to_dict(), name="impostor")
    write_json(shelf, "peers.json",
               [fresh.to_dict(), expired.to_dict(), future.to_dict(),
                forged_peer, {"bogus": 1}])

    holder_fresh = HolderStatement(
        work_ids=[record.work_id], created_at=now - 60,
        expires_at=now + 3600).sign_with(Identity.generate())
    holder_expired = HolderStatement(
        work_ids=[record.work_id], created_at=now - 7200,
        expires_at=now - 3600).sign_with(Identity.generate())
    write_json(shelf, "holder_statements.json",
               [holder_fresh.to_dict(), holder_expired.to_dict()])

    report = repair_shelf(shelf, apply=True, now=now)
    assert report.exit_code == 0
    by_file = {s.filename: s for s in report.state_files}
    # The forged record's title carries an escape sequence, so it
    # is now malformed structurally, before signature checking.
    assert by_file["records.json"].dropped == {"malformed": 3}
    assert by_file["collections.json"].dropped == {"malformed": 1}
    assert by_file["peers.json"].dropped == {
        "malformed": 1, "invalid signature": 1, "expired": 1}
    assert by_file["holder_statements.json"].dropped == {"expired": 1}
    assert all(s.done for s in report.state_files)
    # The hostile title never reaches the terminal unsanitized.
    assert "\x1b" not in format_repair_report(report)

    kept_records = read_json(shelf, "records.json")
    assert len(kept_records) == 1
    assert kept_records[0]["future_field"] == {"kept": True}
    assert kept_records[0]["title"] == "Repair Book"
    assert read_json(shelf, "collections.json") == []
    kept_peers = read_json(shelf, "peers.json")
    # Fresh kept; future-dated kept too (a clock problem is not
    # provably garbage); expired and forged gone.
    assert {p["name"] for p in kept_peers} == {"fresh-shelf",
                                               "future-shelf"}
    kept_holders = read_json(shelf, "holder_statements.json")
    assert [h["node_key"] for h in kept_holders] == [
        holder_fresh.node_key]
    # The repaired shelf loads and audits clean of catalog problems.
    assert len(Node("shelf", path=shelf).records) == 1
    assert not [f for f in audit_shelf(shelf).problems
                if f.check == "catalog"]


def test_unparseable_state_file_untouched_and_unrepairable(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    (shelf / "records.json").write_text("{not json", encoding="utf-8")
    orphan = add_orphan(shelf)
    report = repair_shelf(shelf, apply=True)
    assert report.exit_code == 1
    # Left exactly as it was; repair does not guess.
    assert (shelf / "records.json").read_text(
        encoding="utf-8") == "{not json"
    issue = [i for i in report.unrepairable
             if "records.json" in i.message]
    assert len(issue) == 1 and "backup" in issue[0].remedy
    # Other provably safe repairs still happen.
    assert not orphan.exists()
    assert main(["--data", str(shelf), "repair", "--apply"]) == 1
    assert (shelf / "records.json").read_text(
        encoding="utf-8") == "{not json"


def test_fail_closed_files_and_keys_never_touched(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    damaged = {
        "trust.json": "{not json",
        "policy.json": '{"languages": "not-a-list"}',
        "declined.json": "{not json",
        "pledges.json": '[{"target": "junk"}]',
        "key_statements.json": '[{"bogus": 1}]',
        "curator.key": "not a key\n",
        "node.key": "also not a key\n",
    }
    for name, content in damaged.items():
        (shelf / name).write_text(content, encoding="utf-8")
    orphan = add_orphan(shelf)
    report = repair_shelf(shelf, apply=True)
    assert report.exit_code == 1
    for name, content in damaged.items():
        assert (shelf / name).read_text(encoding="utf-8") == content
    messages = " ".join(i.message for i in report.unrepairable)
    for name in damaged:
        assert name in messages
    assert not orphan.exists()  # safe repairs still applied


def test_symlinked_chunk_skipped_never_followed(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"bytes outside the shelf")
    link = shelf / "chunks" / hashlib.sha256(b"orphan").hexdigest()
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    report = repair_shelf(shelf, apply=True)
    assert link.is_symlink() and outside.exists()
    assert report.orphan_chunks == [] and report.corrupt_chunks == []
    skipped = [s for s in report.skipped if s.path.startswith("chunks/")]
    assert len(skipped) == 1 and skipped[0].blocking
    assert report.exit_code == 1


def test_symlinked_state_file_skipped_never_followed(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    target = tmp_path / "records-target.json"
    target.write_text('[{"bogus": 1}]', encoding="utf-8")
    (shelf / "records.json").unlink()
    try:
        (shelf / "records.json").symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    report = repair_shelf(shelf, apply=True)
    assert (shelf / "records.json").is_symlink()
    assert target.read_text(encoding="utf-8") == '[{"bogus": 1}]'
    assert report.state_files == []
    assert report.exit_code == 1


def test_idempotent_apply_twice(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    add_orphan(shelf)
    records = read_json(shelf, "records.json")
    records.append({"bogus": 1})
    write_json(shelf, "records.json", records)
    write_json(shelf, "pinned.json",
               read_json(shelf, "pinned.json") + ["junk"])
    first = repair_shelf(shelf, apply=True)
    assert first.actions == 3 and first.exit_code == 0
    after_first = snapshot(shelf)
    second = repair_shelf(shelf, apply=True)
    assert second.actions == 0 and second.exit_code == 0
    assert snapshot(shelf) == after_first
    assert audit_shelf(shelf).ok


def test_missing_shelf_is_clean_error(tmp_path, capsys):
    missing = tmp_path / "no-such-shelf"
    report = repair_shelf(missing, apply=True)
    assert report.shelf_missing and report.exit_code == 1
    assert main(["--data", str(missing), "repair"]) == 1
    captured = capsys.readouterr()
    assert "no shelf directory" in captured.err
    assert "Traceback" not in captured.err
    assert not missing.exists()  # repair creates nothing
    assert main(["--data", str(missing), "repair", "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["shelf_missing"] is True


def test_cli_json_shape(tmp_path, capsys):
    shelf, _, _, record = make_shelf(tmp_path)
    orphan = add_orphan(shelf)
    assert main(["--data", str(shelf), "repair", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["apply"] is False and payload["ok"] is True
    assert payload["summary"]["orphan_chunks"] == 1
    assert payload["summary"]["orphan_bytes"] == orphan.stat().st_size
    assert payload["orphan_chunks"][0]["chunk_id"] == orphan.name
    assert payload["orphan_chunks"][0]["done"] is False
    assert payload["corrupt_chunks"] == []
    assert payload["state_files"] == []
    assert payload["unrepairable"] == [] and payload["skipped"] == []
    assert orphan.exists()  # dry run
    assert main(["--data", str(shelf), "repair", "--apply",
                 "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["orphan_chunks"][0]["done"] is True
    assert not orphan.exists()
    assert record.work_id  # shelf itself untouched


def test_unreadable_manifests_block_orphan_cleanup(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    (shelf / "manifests.json").write_text("{broken", encoding="utf-8")
    orphan = add_orphan(shelf)
    held_chunk = chunk_files(shelf)[0]
    report = repair_shelf(shelf, apply=True)
    assert report.exit_code == 1
    # Without every manifest, "referenced by nothing" is unprovable:
    # neither the orphan nor the held chunk is deleted, and the
    # manifest file itself is never edited.
    assert orphan.exists() and held_chunk.exists()
    assert report.orphan_chunks == []
    assert (shelf / "manifests.json").read_text(
        encoding="utf-8") == "{broken"
    assert any("manifests.json" in i.message
               for i in report.unrepairable)


def test_intact_wrong_size_chunk_kept_manifest_blamed(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    chunk = chunk_files(shelf)[0]
    manifests = read_json(shelf, "manifests.json")
    # The chunk is intact; the manifest now implies a different
    # length for it. Deleting intact data would not be provably
    # safe, so repair keeps it and blames the manifest.
    manifests[0]["size"] = 10
    manifests[0]["chunk_size"] = 10
    write_json(shelf, "manifests.json", manifests)
    report = repair_shelf(shelf, apply=True)
    assert chunk.exists()
    assert report.corrupt_chunks == [] and report.orphan_chunks == []
    assert report.exit_code == 1
    assert any("manifest does not describe" in i.message
               for i in report.unrepairable)


def test_malformed_pins_dropped_valid_pin_kept_without_manifest(tmp_path):
    shelf, _, _, record = make_shelf(tmp_path)
    unknown = "cl1-" + "ab" * 32
    write_json(shelf, "pinned.json",
               [record.work_id, unknown, "junk", 42, None])
    report = repair_shelf(shelf, apply=True)
    # The valid pin with no manifest is kept (never silently
    # unpinned) and reported; only malformed entries drop.
    assert read_json(shelf, "pinned.json") == [record.work_id, unknown]
    assert report.state_files[0].dropped == {"malformed": 3}
    assert report.exit_code == 1
    assert any(unknown in i.message for i in report.unrepairable)


def test_corrupt_pending_chunk_removed(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    big = b"x" * 300_000  # two chunks at the default size
    manifest, chunks = split_work(big)
    write_json(shelf, "pending.json", [manifest.to_dict()])
    first = manifest.chunk_ids[0]
    damaged = bytearray(chunks[first])
    damaged[0] ^= 0xFF
    (shelf / "chunks" / first).write_bytes(bytes(damaged))
    report = repair_shelf(shelf, apply=True)
    assert [c.chunk_id for c in report.corrupt_chunks] == [first]
    assert not (shelf / "chunks" / first).exists()
    # A pending work missing chunks is normal resumable state.
    assert report.exit_code == 0
    assert audit_shelf(shelf).ok


def test_unknown_and_derived_files_untouched(tmp_path):
    shelf, _, _, _ = make_shelf(tmp_path)
    (shelf / "notes.txt").write_text("operator notes", encoding="utf-8")
    (shelf / "chunks" / "README").write_text("stray", encoding="utf-8")
    (shelf / "reading.json").write_text("{broken", encoding="utf-8")
    before = snapshot(shelf)
    report = repair_shelf(shelf, apply=True)
    assert report.exit_code == 0 and report.actions == 0
    assert snapshot(shelf) == before
    assert any("not chunks" in s.reason for s in report.skipped)
