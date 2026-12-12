"""Peer directory files: publish and import a signed noticeboard by
file, with hostile-input refusal and no dialing on import."""

import json
import time

import pytest

from cypherlibrary import Identity, Node, announce, publish_directory
from cypherlibrary.cli import main as cli_main
from cypherlibrary.peers import (
    DIRECTORY_FORMAT,
    MAX_DIRECTORY_BYTES,
    DirectoryError,
    PeerAnnouncement,
    PeerDirectory,
    import_directory,
    parse_directory,
    serialize_directory,
)

NOW = int(time.time())


def make_announcement(name="shelf-a", address="http://203.0.113.10:8788", **kwargs):
    return announce(Identity.generate(), name, [address], **kwargs)


def directory_bytes(announcements, name="noticeboard", publisher=None):
    directory = publish_directory(publisher or Identity.generate(), name, announcements)
    return serialize_directory(directory)


def test_directory_file_round_trips_and_teaches_a_fresh_node():
    data = directory_bytes([
        make_announcement(),
        make_announcement(name="shelf-b", address="http://203.0.113.11:8788"),
    ])
    node = Node("reader")
    report = import_directory(node, data)
    assert (report.entries, report.learned, report.rejected) == (2, 2, 0)
    assert [peer.name for peer in node.known_peers()] == ["shelf-a", "shelf-b"]
    # Re-importing the same file teaches nothing new and rolls nothing back.
    again = import_directory(node, data)
    assert (again.learned, again.already_known) == (0, 2)


def test_tampered_publisher_signature_refuses_the_whole_file():
    payload = json.loads(directory_bytes([make_announcement()]))
    # Slip an extra entry into somebody else's noticeboard.
    payload["directory"]["announcements"].append(
        make_announcement(name="impostor").to_dict())
    node = Node("reader")
    with pytest.raises(DirectoryError, match="publisher signature"):
        import_directory(node, json.dumps(payload).encode())
    assert node.known_peers() == []


def test_forged_expired_and_duplicate_entries_are_counted_not_fatal():
    good_identity = Identity.generate()
    older = PeerAnnouncement(
        name="shelf-a", addresses=["http://203.0.113.10:8788"],
        created_at=NOW - 3600, expires_at=NOW + 3600,
    ).sign_with(good_identity)
    newer = PeerAnnouncement(
        name="shelf-a", addresses=["http://203.0.113.20:8788"],
        created_at=NOW, expires_at=NOW + 3600,
    ).sign_with(good_identity)
    forged = make_announcement(name="shelf-b", address="http://203.0.113.11:8788")
    forged.addresses = ["http://198.51.100.1:8788"]  # publisher cannot redirect
    expired = PeerAnnouncement(
        name="gone", addresses=["http://203.0.113.12:8788"],
        created_at=NOW - 10_000, expires_at=NOW - 5_000,
    ).sign_with(Identity.generate())
    node = Node("reader")
    report = import_directory(
        node, directory_bytes([older, newer, forged, expired]))
    assert (report.entries, report.learned) == (4, 1)
    assert (report.duplicates, report.rejected, report.expired) == (1, 1, 1)
    # The newest entry for the key won, not the first listed.
    assert node.known_peers()[0].addresses == ["http://203.0.113.20:8788"]


def test_malformed_oversized_and_wrong_format_files_refused():
    node = Node("reader")
    for data in (
        b"not json",
        b"[1, 2, 3]",
        json.dumps({"format": "cypherlibrary-catalog-bundle/1",
                    "directory": {}}).encode(),
        json.dumps({"format": DIRECTORY_FORMAT}).encode(),
        json.dumps({"format": DIRECTORY_FORMAT,
                    "directory": "nope"}).encode(),
        b"x" * (MAX_DIRECTORY_BYTES + 1),
        b"[" * 10_000 + b"]" * 10_000,  # nesting bomb, not a crash
    ):
        with pytest.raises(DirectoryError):
            import_directory(node, data)
    assert node.known_peers() == []


def test_future_dated_directory_refused():
    directory = PeerDirectory(
        name="from tomorrow",
        announcements=[make_announcement().to_dict()],
        created_at=NOW + 86_400,
    ).sign_with(Identity.generate())
    with pytest.raises(DirectoryError, match="future"):
        parse_directory(serialize_directory(directory))
    # The same file parses once its date is no longer in the future.
    assert parse_directory(
        serialize_directory(directory), now=NOW + 90_000).name == "from tomorrow"


def test_unknown_fields_claiming_keys_are_ignored():
    payload = json.loads(directory_bytes([make_announcement()]))
    payload["curator_key"] = "ab" * 32
    payload["directory"]["private_key"] = "cd" * 32
    node = Node("reader")
    report = import_directory(node, json.dumps(payload).encode())
    assert report.learned == 1
    assert not hasattr(report.directory, "private_key")


def test_cli_export_import_and_own_announcement_exclusion(tmp_path, capsys):
    shelf = tmp_path / "shelf"
    # The operator announces their own shelf and learns a peer.
    assert cli_main(["--data", str(shelf), "--name", "mine", "announce",
                     "http://203.0.113.30:8788"]) == 0
    node = Node("mine", path=shelf)
    assert node.add_peer_announcement(
        make_announcement(name="theirs", address="http://203.0.113.31:8788"))

    directory_file = tmp_path / "peers.json"
    assert cli_main(["--data", str(shelf), "--name", "mine",
                     "export-directory", str(directory_file)]) == 0
    out = capsys.readouterr().out
    assert "Your own announcement was left out" in out
    exported = parse_directory(directory_file.read_bytes())
    assert [entry.name for entry in exported.entries()] == ["theirs"]
    # Default directory name comes from the node name; the
    # subcommand's --name must not shadow the global one.
    assert exported.name == "mine peer directory"

    # --include-own lists it, with the linking warning.
    assert cli_main(["--data", str(shelf), "--name", "mine",
                     "export-directory", str(directory_file),
                     "--include-own"]) == 0
    assert "linking that identity" in capsys.readouterr().out
    exported = parse_directory(directory_file.read_bytes())
    assert sorted(entry.name for entry in exported.entries()) == ["mine", "theirs"]

    # A fresh shelf imports it and learns both, dialing nothing.
    fresh = tmp_path / "fresh"
    assert cli_main(["--data", str(fresh), "import-directory",
                     str(directory_file)]) == 0
    out = capsys.readouterr().out
    assert "2 learned" in out and "learned, not dialed" in out
    assert cli_main(["--data", str(fresh), "peers"]) == 0
    assert "theirs" in capsys.readouterr().out


def test_cli_export_with_nothing_to_publish_and_bad_import(tmp_path, capsys):
    empty = tmp_path / "empty"
    assert cli_main(["--data", str(empty), "export-directory",
                     str(tmp_path / "peers.json")]) == 1
    assert "No fresh peer announcements" in capsys.readouterr().err

    bad = tmp_path / "bad.json"
    bad.write_bytes(b"{}")
    assert cli_main(["--data", str(empty), "import-directory",
                     str(bad)]) == 1
    assert "Refused directory" in capsys.readouterr().err


def test_cli_import_sanitizes_hostile_directory_name(tmp_path, capsys):
    data = directory_bytes([make_announcement()], name="evil\x1b[2Jnoticeboard")
    hostile = tmp_path / "hostile.json"
    hostile.write_bytes(data)
    assert cli_main(["--data", str(tmp_path / "shelf"),
                     "import-directory", str(hostile)]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "evil?[2Jnoticeboard" in out
