"""Capped state files load as hostile input.

pending.json and holder_statements.json used to be sliced to their
kept cap before validation, so junk entries at the front of a
copied/restored shelf consumed every slot and the real pending
manifest / holder statement behind them silently vanished at
startup. The caps now apply after validation, under a bounded scan.
A duplicate manifest later in manifests.json also no longer replaces
the first valid one for a work.
"""

import json

from cypherlibrary import Identity, Node
from cypherlibrary.node import (
    MAX_KNOWN_HOLDER_STATEMENTS,
    MAX_PENDING_WORKS,
)
from cypherlibrary.work import Manifest, chunk_id_for, work_id_for


def manifest_for(data):
    return Manifest(work_id_for(data), len(data), 256 * 1024,
                    [chunk_id_for(data)])


def test_pending_junk_does_not_crowd_out_real_manifest(tmp_path):
    real = manifest_for(b"hello")
    (tmp_path / "pending.json").write_text(json.dumps(
        [{"junk": 1}] * MAX_PENDING_WORKS + [real.to_dict()]))
    node = Node(path=tmp_path)
    assert list(node.pending) == [real.work_id]


def test_pending_kept_cap_still_applies_after_validation(tmp_path):
    entries = [manifest_for(f"work {i}".encode()).to_dict()
               for i in range(MAX_PENDING_WORKS + 5)]
    (tmp_path / "pending.json").write_text(json.dumps(entries))
    node = Node(path=tmp_path)
    assert len(node.pending) == MAX_PENDING_WORKS


def test_holder_junk_does_not_crowd_out_real_statement(tmp_path):
    origin = Node("origin")
    origin.add_work(b"hello world", Identity.generate(), title="T")
    statement = origin.publish_holder_statement(Identity.generate())
    (tmp_path / "holder_statements.json").write_text(json.dumps(
        [{"junk": 1}] * MAX_KNOWN_HOLDER_STATEMENTS
        + [statement.to_dict()]))
    node = Node(path=tmp_path)
    assert list(node.holder_statements) == [statement.node_key]


def test_duplicate_manifest_does_not_replace_first(tmp_path):
    data = b"hello"
    real = manifest_for(data)
    # Same work ID, structurally valid, different chunk claim.
    impostor = Manifest(real.work_id, len(data), 256 * 1024,
                        [chunk_id_for(b"other")])
    (tmp_path / "manifests.json").write_text(json.dumps(
        [real.to_dict(), impostor.to_dict()]))
    (tmp_path / "pending.json").write_text(json.dumps(
        [manifest_for(b"pending").to_dict(),
         Manifest(work_id_for(b"pending"), 7, 256 * 1024,
                  [chunk_id_for(b"other")]).to_dict()]))
    node = Node(path=tmp_path)
    assert node.manifests[real.work_id].chunk_ids == real.chunk_ids
    pending = node.pending[work_id_for(b"pending")]
    assert pending.chunk_ids == [chunk_id_for(b"pending")]
