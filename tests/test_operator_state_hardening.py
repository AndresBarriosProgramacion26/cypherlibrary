"""Adversarial review of the remaining operator state files.

peers.json, trust.json, policy.json, pledges.json, declined.json and
key_statements.json travel in backups and copied shelves. Reproduced
before the fix: a trust list holding an unhashable entry crashed
startup with a TypeError instead of the named fail-closed refusal;
declined.json silently dropped malformed entries (an unpin decision
could vanish and sync would re-pin the work) and loaded an unbounded
list; peers.json was scanned and signature-verified without bound,
and a peer name carrying escape sequences or bidi controls verified
and was printed raw by the 'peers' listing; a future-dated key
statement that ingest would refuse to learn loaded from disk and no
later honest rotation could supersede it; a policy entry carrying
escape sequences reached the terminal in 'policy show'; trust and
policy caps were checked only after scanning millions of duplicate
entries; a pledge dated years in the future bound the shelf at once.
"""

import json
import time

import pytest

from cypherlibrary import Identity, Node, announce, rotate_statement
from cypherlibrary.node import MAX_DECLINED_WORKS, MAX_PEERS_SCANNED
from cypherlibrary.policy import MAX_POLICY_ENTRIES, PinPolicy
from cypherlibrary.trust import MAX_BLOCKED_CURATORS, TrustList


def _write(path, name, data):
    (path / name).write_text(json.dumps(data), encoding="utf-8")


def test_trust_unhashable_entry_is_named_refusal_not_crash(tmp_path):
    _write(tmp_path, "trust.json", {"blocked": [["not-a-key"]]})
    with pytest.raises(ValueError, match="refusing to start"):
        Node(path=tmp_path)


def test_trust_and_policy_caps_apply_to_raw_input():
    # Duplicates count toward the cap, so the refusal comes before
    # scanning/normalizing an unbounded duplicate flood.
    with pytest.raises(ValueError, match="too many"):
        TrustList.from_dict(
            {"blocked": ["a" * 64] * (MAX_BLOCKED_CURATORS + 1)})
    with pytest.raises(ValueError, match="too many"):
        PinPolicy.from_dict(
            {"languages": ["pt"] * (MAX_POLICY_ENTRIES + 1)})


def test_declined_malformed_entry_fails_closed(tmp_path):
    _write(tmp_path, "declined.json",
           ["cl1-" + "a" * 64, "cl1-corrupt", 42])
    with pytest.raises(ValueError, match="not work IDs"):
        Node(path=tmp_path)


def test_declined_oversized_list_refused_not_truncated(tmp_path):
    _write(tmp_path, "declined.json",
           [f"cl1-{i:064x}" for i in range(MAX_DECLINED_WORKS + 1)])
    with pytest.raises(ValueError, match="too many"):
        Node(path=tmp_path)


def test_declined_valid_list_still_loads(tmp_path):
    _write(tmp_path, "declined.json", ["cl1-" + "a" * 64] * 2)
    assert Node(path=tmp_path).declined == {"cl1-" + "a" * 64}


def test_peers_load_scan_is_bounded(tmp_path):
    real = announce(Identity.generate(), "real shelf",
                    ["https://example.org:8788"])
    junk = [{"name": "x"}] * MAX_PEERS_SCANNED
    _write(tmp_path, "peers.json", junk + [real.to_dict()])
    # Past the scan bound the entry is not read (the shelf itself
    # never writes more than the known-peer cap); junk before it
    # within the bound does not stop real entries loading.
    assert Node(path=tmp_path).peers == {}
    _write(tmp_path, "peers.json", junk[:10] + [real.to_dict()])
    assert len(Node(path=tmp_path).peers) == 1


def test_peer_name_with_terminal_controls_never_verifies(tmp_path):
    evil = announce(Identity.generate(),
                    "shelf\x1b[2J\x1b[H fake \u202eevil",
                    ["https://example.org:8788"])
    assert not evil.verify()
    _write(tmp_path, "peers.json", [evil.to_dict()])
    assert Node(path=tmp_path).peers == {}


def test_future_dated_key_statement_refused_at_load(tmp_path):
    curator, successor = Identity.generate(), Identity.generate()
    future = rotate_statement(
        curator, successor.public_key_hex,
        issued_at=int(time.time()) + 10 * 365 * 86_400)
    assert not future.is_timely()
    _write(tmp_path, "key_statements.json", [future.to_dict()])
    with pytest.raises(ValueError, match="future-dated"):
        Node(path=tmp_path)
    # A timely statement in the same file shape still loads.
    timely = rotate_statement(curator, successor.public_key_hex)
    _write(tmp_path, "key_statements.json", [timely.to_dict()])
    assert len(Node(path=tmp_path).key_statements) == 1


def test_policy_entry_with_terminal_controls_refused(tmp_path):
    with pytest.raises(ValueError, match="printable"):
        PinPolicy.from_dict({"tags": ["hist\x1b[2Jory"]})
    _write(tmp_path, "policy.json", {"tags": ["a\u202eb"]})
    with pytest.raises(ValueError, match="refusing to start"):
        Node(path=tmp_path)


def test_future_dated_pledge_refused_at_load(tmp_path):
    _write(tmp_path, "pledges.json", [{
        "target": "cl1col-" + "b" * 64,
        "pledged_at": int(time.time()) + 10 * 365 * 86_400,
        "until": None,
        "note": "",
    }])
    with pytest.raises(ValueError, match="future"):
        Node(path=tmp_path)
