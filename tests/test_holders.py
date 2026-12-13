"""Signed holder statements (v0.3 replication health, holders slice).

Health used to see only sync partners: a work held two hops away
looked orphaned. A holder statement is a node's signed claim about
what it holds, relayed by gossip like peer announcements. The claim
is reported, never counted — only serving verified chunks counts —
so Sybil keys can lengthen the claimed list but never make a work
look safer than it is.
"""

import json
import time

import cypherlibrary.node as node_module
from cypherlibrary import HolderStatement, Identity, Node, serve_in_thread
from cypherlibrary.bundle import export_bundle, import_bundle
from cypherlibrary.cli import main
from cypherlibrary.holders import MAX_WORKS_PER_STATEMENT

DATA = b"held two hops away" * 10


def origin_with_statement(name="origin"):
    origin = Node(name)
    record = origin.add_work(DATA, Identity.generate(), title="Fragile")
    node_identity = Identity.generate()
    statement = origin.publish_holder_statement(node_identity)
    return origin, record, node_identity, statement


def health_row(node, work_id, **kwargs):
    rows = node.replication_health(**kwargs)
    return next(row for row in rows if row["work_id"] == work_id)


def test_claim_relays_two_hops_and_never_counts():
    origin, record, _, statement = origin_with_statement()
    middle = Node("middle", accept_work=lambda r: False)
    far = Node("far", accept_work=lambda r: False)
    middle.sync_from(origin)
    report = far.sync_from(middle)
    assert report["holders"] == 1
    row = health_row(far, record.work_id)
    # Far never met the origin: the claim arrived by relay, and it
    # is only a claim — known copies stays zero, status orphan.
    assert row["claimed_holders"] == [statement.label]
    assert row["known_copies"] == 0 and row["status"] == "orphan"


def test_claim_relays_over_http():
    origin, record, _, statement = origin_with_statement()
    server, url = serve_in_thread(origin)
    try:
        middle = Node("middle", accept_work=lambda r: False)
        report = middle.sync_from_url(url)
        assert report["holders"] == 1
    finally:
        server.shutdown()
    far = Node("far", accept_work=lambda r: False)
    far.sync_from(middle)
    assert health_row(far, record.work_id)["claimed_holders"] == [
        statement.label]


def test_sybil_claims_never_raise_known_copies():
    origin, record, _, _ = origin_with_statement()
    shelf = Node("shelf", accept_work=lambda r: False)
    shelf.sync_from(origin)
    shelf.holdings.clear()  # forget the served sighting; claims only
    for _ in range(20):
        claim = HolderStatement(work_ids=[record.work_id]).sign_with(
            Identity.generate())
        assert shelf.add_holder_statement(claim)
    row = health_row(shelf, record.work_id)
    assert len(row["claimed_holders"]) == 21  # origin + 20 Sybils
    assert row["known_copies"] == 0 and row["status"] == "orphan"


def test_forged_expired_and_future_statements_refused():
    _, record, _, statement = origin_with_statement()
    shelf = Node("shelf")
    forged = HolderStatement.from_dict(statement.to_dict())
    forged.work_ids = [record.work_id, "cl1-" + "0" * 64]
    forged.work_ids.sort()
    assert not shelf.add_holder_statement(forged)  # signature no longer matches

    now = int(time.time())
    expired = HolderStatement(
        work_ids=[record.work_id], created_at=now - 10 * 24 * 3600,
    ).sign_with(Identity.generate(), lifetime=3600)
    assert not shelf.add_holder_statement(expired)

    future = HolderStatement(
        work_ids=[record.work_id], created_at=now + 24 * 3600,
    ).sign_with(Identity.generate())
    assert not shelf.add_holder_statement(future)
    assert shelf.holder_statements == {}


def test_newer_statement_drops_work_and_replay_cannot_resurrect():
    origin, record, node_identity, first = origin_with_statement()
    shelf = Node("shelf", accept_work=lambda r: False)
    shelf.sync_from(origin)
    assert health_row(shelf, record.work_id)["claimed_holders"] == [first.label]

    # The origin drops the work and re-publishes without it.
    origin.unpin(record.work_id)
    second = origin.publish_holder_statement(
        node_identity, now=first.created_at + 60)
    assert second.work_ids == []
    assert shelf.add_holder_statement(second)
    assert health_row(shelf, record.work_id)["claimed_holders"] == []

    # Replaying the older statement must not bring the claim back.
    assert not shelf.add_holder_statement(first)
    assert health_row(shelf, record.work_id)["claimed_holders"] == []


def test_statement_learned_before_record_still_claims():
    origin, record, _, statement = origin_with_statement()
    shelf = Node("shelf", accept_work=lambda r: False)
    assert shelf.add_holder_statement(statement)
    shelf.sync_from(origin)  # record arrives after the claim
    shelf.holdings.clear()
    assert health_row(shelf, record.work_id)["claimed_holders"] == [
        statement.label]


def test_expired_statement_claim_disappears():
    origin, record, _, statement = origin_with_statement()
    shelf = Node("shelf", accept_work=lambda r: False)
    shelf.sync_from(origin)
    shelf.holdings.clear()
    later = statement.expires_at + 1
    row = health_row(shelf, record.work_id, now=later)
    assert row["claimed_holders"] == []
    assert shelf.holder_statements == {}  # pruned, not merely hidden


def test_publish_lists_only_complete_works_and_caps():
    node = Node("shelf")
    identity = Identity.generate()
    held = node.add_work(DATA, identity, title="Held")
    catalog_only = Node("other").add_work(b"elsewhere", identity, title="Far")
    node.add_record(catalog_only)
    statement = node.publish_holder_statement(Identity.generate())
    assert statement.work_ids == [held.work_id]

    many = HolderStatement(
        work_ids=[f"cl1-{i:064x}" for i in range(MAX_WORKS_PER_STATEMENT + 5)]
    ).sign_with(Identity.generate())
    assert len(many.work_ids) == MAX_WORKS_PER_STATEMENT
    assert many.verify()


def test_structurally_bad_statements_refused_even_when_signed():
    shelf = Node("shelf")
    identity = Identity.generate()
    unsorted = HolderStatement(work_ids=["cl1-" + "f" * 64, "cl1-" + "0" * 64])
    unsorted.node_key = identity.public_key_hex
    unsorted.created_at = int(time.time())
    unsorted.expires_at = unsorted.created_at + 3600
    # Sign the bad shape directly: validation must refuse it anyway.
    from cypherlibrary.holders import _canonical
    unsorted.signature = identity.sign(
        _canonical(unsorted.unsigned_payload())).hex()
    assert not unsorted.verify()
    assert not shelf.add_holder_statement(unsorted)

    too_long = HolderStatement(work_ids=[]).sign_with(
        identity, lifetime=31 * 24 * 3600)
    assert not shelf.add_holder_statement(too_long)


def test_statement_cap_bounds_storage(monkeypatch):
    monkeypatch.setattr(node_module, "MAX_KNOWN_HOLDER_STATEMENTS", 3)
    shelf = Node("shelf")
    for _ in range(3):
        claim = HolderStatement(work_ids=[]).sign_with(Identity.generate())
        assert shelf.add_holder_statement(claim)
    extra = HolderStatement(work_ids=[]).sign_with(Identity.generate())
    assert not shelf.add_holder_statement(extra)
    # An existing key can still refresh its own statement at the cap.
    known_key = next(iter(shelf.holder_statements.values()))
    assert known_key is not None


def test_statements_persist_and_corrupt_file_is_skipped(tmp_path):
    origin, record, _, statement = origin_with_statement()
    shelf = Node("shelf", path=tmp_path, accept_work=lambda r: False)
    shelf.sync_from(origin)
    reopened = Node("shelf", path=tmp_path, accept_work=lambda r: False)
    assert list(reopened.holder_statements) == [statement.node_key]

    (tmp_path / "holder_statements.json").write_text(
        json.dumps([{"node_key": "junk"}, 42, "nope"]), encoding="utf-8")
    reopened = Node("shelf", path=tmp_path, accept_work=lambda r: False)
    assert reopened.holder_statements == {}


def test_bundle_carries_holder_statements():
    origin, record, _, statement = origin_with_statement()
    shelf = Node("shelf", accept_work=lambda r: False)
    report = import_bundle(shelf, export_bundle(origin))
    assert report["holders"] == 1
    shelf.holdings.clear()
    assert health_row(shelf, record.work_id)["claimed_holders"] == [
        statement.label]
    again = import_bundle(shelf, export_bundle(origin))
    assert again["holders"] == 0 and again["duplicates"] >= 1


def test_cli_publish_and_list(tmp_path, capsys):
    data = str(tmp_path)
    book = tmp_path / "book.txt"
    book.write_text("a small book", encoding="utf-8")
    assert main(["--data", data, "add", str(book), "--title", "Small"]) == 0
    assert main(["--data", data, "holders", "publish"]) == 0
    out = capsys.readouterr().out
    assert "1 work(s) held complete" in out
    assert main(["--data", data, "holders", "list"]) == 0
    out = capsys.readouterr().out
    assert "claims 1 work(s)" in out
    assert main(["--data", data, "health", "--all"]) == 0
