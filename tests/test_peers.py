"""Peer discovery: signed announcements, directories, gossip learning,
and the refusal to dial private addresses by default."""

import time

from cypherlibrary import Identity, Node, announce, publish_directory, serve_in_thread
from cypherlibrary.peers import PeerAnnouncement, PeerDirectory, is_public_address

NOW = int(time.time())


def make_announcement(name="shelf-a", address="http://203.0.113.10:8788", **kwargs):
    return announce(Identity.generate(), name, [address], **kwargs)


def test_announcement_verifies_and_round_trips():
    announcement = make_announcement()
    assert announcement.verify() and announcement.is_fresh()
    restored = PeerAnnouncement.from_dict(announcement.to_dict())
    assert restored.verify() and restored.announcement_id == announcement.announcement_id


def test_tampered_or_forged_announcement_refused():
    announcement = make_announcement()
    announcement.addresses = ["http://198.51.100.99:8788"]  # redirect after signing
    assert not announcement.verify()
    assert not Node("reader").add_peer_announcement(announcement)


def test_bad_addresses_refused():
    for address in (
        "ftp://example.org:8788",               # wrong scheme
        "http://user:secret@example.org:8788",  # embedded credentials
        "http://example.org:8788/#frag",        # fragment
        "http://exa mple.org:8788",             # whitespace
        "http:///no-host",
        "http://example.org:99999",             # port out of range
    ):
        announcement = announce(Identity.generate(), "shelf", [address])
        assert not announcement.validate(), address
    too_many = announce(
        Identity.generate(), "shelf",
        [f"http://203.0.113.{i}:8788" for i in range(20)],
    )
    assert not too_many.validate()


def test_expired_and_future_dated_announcements_refused():
    identity = Identity.generate()
    expired = PeerAnnouncement(
        name="old", addresses=["http://203.0.113.10:8788"],
        created_at=NOW - 10_000, expires_at=NOW - 5_000,
    ).sign_with(identity)
    assert expired.verify() and not expired.is_fresh()
    assert not Node("reader").add_peer_announcement(expired)

    future = PeerAnnouncement(
        name="future", addresses=["http://203.0.113.10:8788"],
        created_at=NOW + 86_400, expires_at=NOW + 90_000,
    ).sign_with(identity)
    assert not Node("reader").add_peer_announcement(future)

    eternal = PeerAnnouncement(
        name="eternal", addresses=["http://203.0.113.10:8788"],
        created_at=NOW, expires_at=NOW + 10 * 365 * 86_400,
    ).sign_with(identity)
    assert not eternal.validate()  # lifetime is capped; re-announce instead


def test_replay_cannot_roll_back_a_peer_address():
    identity = Identity.generate()
    node = Node("reader")
    newer = PeerAnnouncement(
        name="shelf", addresses=["http://203.0.113.20:8788"],
        created_at=NOW, expires_at=NOW + 3600,
    ).sign_with(identity)
    older = PeerAnnouncement(
        name="shelf", addresses=["http://203.0.113.10:8788"],
        created_at=NOW - 3600, expires_at=NOW + 3600,
    ).sign_with(identity)
    assert node.add_peer_announcement(newer)
    assert not node.add_peer_announcement(older)  # stale replay refused
    assert node.known_peers()[0].addresses == ["http://203.0.113.20:8788"]


def test_directory_entries_must_verify_under_their_own_keys():
    good = make_announcement()
    forged = make_announcement(name="shelf-b", address="http://203.0.113.11:8788")
    forged.addresses = ["http://198.51.100.1:8788"]  # publisher cannot redirect
    directory = publish_directory(Identity.generate(), "noticeboard", [good, forged])
    entries = directory.entries()
    assert [entry.name for entry in entries] == ["shelf-a"]

    tampered = PeerDirectory.from_dict(directory.to_dict())
    tampered.name = "someone else's noticeboard"
    assert tampered.entries() == []  # publisher signature no longer matches

    node = Node("reader")
    assert node.add_peer_directory(directory) == 1
    assert node.known_peers()[0].name == "shelf-a"


def test_discovery_gossips_through_sync():
    origin, middle, reader = Node("origin"), Node("middle"), Node("reader")
    origin.add_peer_announcement(make_announcement())
    middle.sync_from(origin)
    assert [p.name for p in middle.known_peers()] == ["shelf-a"]
    report = reader.sync_from(middle)  # reader never met origin
    assert report["peers"] == 1
    assert reader.known_peers()[0].addresses == ["http://203.0.113.10:8788"]


def test_peers_persist_and_expire(tmp_path):
    node = Node("shelf", path=tmp_path)
    node.add_peer_announcement(make_announcement())
    reopened = Node("shelf", path=tmp_path)
    assert [p.name for p in reopened.known_peers()] == ["shelf-a"]
    assert reopened.known_peers(now=NOW + 30 * 86_400) == []  # pruned, not hidden
    assert Node("shelf", path=tmp_path).known_peers() == []


def test_public_address_classification():
    assert is_public_address("http://203.0.113.10:8788") is False  # TEST-NET-3, not global
    assert is_public_address("http://8.8.8.8:8788") is True
    assert is_public_address("http://127.0.0.1:8788") is False
    assert is_public_address("http://192.168.1.5:8788") is False
    assert is_public_address("http://169.254.169.254/latest") is False
    assert is_public_address("http://localhost:8788") is False
    assert is_public_address("http://shelf.local:8788") is False
    assert is_public_address("https://shelf.example.org:8788") is True


def test_sync_from_known_peers_skips_private_by_default():
    node = Node("reader")
    node.add_peer_announcement(
        announce(Identity.generate(), "lan-shelf", ["http://127.0.0.1:9"])
    )
    report = node.sync_from_known_peers()
    assert report["peers_skipped_private"] == 1 and report["peers_tried"] == 0


def test_end_to_end_discovery_over_http():
    """A reader who was only handed one URL learns a second shelf from
    the first, then syncs a work from the second without being handed
    its URL."""
    curator = Identity.generate()
    shelf_b = Node("shelf-b")
    record = shelf_b.add_work(b"a preserved work", curator, title="Preserved")
    server_b, url_b = serve_in_thread(shelf_b)
    shelf_a = Node("shelf-a")
    shelf_a.add_peer_announcement(announce(Identity.generate(), "shelf-b", [url_b]))
    server_a, url_a = serve_in_thread(shelf_a)
    try:
        reader = Node("reader")
        report = reader.sync_from_url(url_a)  # only URL the reader was given
        assert report["peers"] == 1
        assert not reader.has_work(record.work_id)
        # url_b is loopback, so the LAN opt-in is required to dial it.
        assert reader.sync_from_known_peers()["peers_skipped_private"] == 1
        result = reader.sync_from_known_peers(allow_private=True)
        assert result["peers_synced"] == 1 and result["works"] == 1
        assert reader.get_work(record.work_id) == b"a preserved work"
    finally:
        server_a.shutdown()
        server_b.shutdown()
