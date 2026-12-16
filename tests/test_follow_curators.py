"""Following curators: a local reader choice, never published.

Stage 2 of Álesson's writing/commenting space: notes and
collections from curators you follow are highlighted and replicate
preferentially, chronological by claimed date, no ranking. Who you
follow is your business — no signed record, no gossip, no bundle
carries it — and blocked beats followed, always.
"""

import http.client
import re
import urllib.parse

import pytest

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.cli import main as cli_main
from cypherlibrary.node import MAX_FOLLOWED_CURATORS
from cypherlibrary.reader import Reader

BOOK = b"Chapter one. A book worth arguing about.\n"
BOOK2 = b"Another book entirely.\n"


@pytest.fixture()
def shelf(tmp_path):
    node = Node(name="follow-shelf", path=tmp_path / "shelf")
    identity = Identity.generate()
    record = node.add_work(BOOK, identity, title="Arguable Book",
                           author="Some Author", format="txt")
    return node, identity, record.work_id


def test_follow_unfollow_persists_locally(shelf, tmp_path):
    node, identity, _work_id = shelf
    other = Identity.generate()
    assert node.follow_curator(other.public_key_hex)
    assert not node.follow_curator(other.public_key_hex)
    assert node.is_following(other.public_key_hex)
    reopened = Node(name="follow-shelf", path=tmp_path / "shelf")
    assert reopened.is_following(other.public_key_hex)
    assert reopened.unfollow_curator(other.public_key_hex)
    assert not reopened.is_following(other.public_key_hex)
    assert not reopened.unfollow_curator(other.public_key_hex)
    with pytest.raises(ValueError):
        node.follow_curator("not-a-key")


def test_follow_cap(shelf):
    node, _identity, _work_id = shelf
    for i in range(MAX_FOLLOWED_CURATORS):
        node.followed_curators.add(f"{i:064x}")
    with pytest.raises(ValueError):
        node.follow_curator("f" * 64)


def test_corrupt_follows_file_fails_closed(shelf, tmp_path):
    node, _identity, _work_id = shelf
    (tmp_path / "shelf" / "follows.json").write_text(
        '["not-a-key"]', encoding="utf-8")
    with pytest.raises(ValueError, match="followed curators"):
        Node(name="follow-shelf", path=tmp_path / "shelf")


def test_blocked_beats_followed(shelf):
    node, identity, work_id = shelf
    critic = Identity.generate()
    node.publish_note(critic, work_id, "Sharp review.",
                      kind="review", rating=2)
    node.follow_curator(critic.public_key_hex)
    assert node.notes_for(work_id)
    node.block_curator(critic.public_key_hex)
    assert not node.is_following(critic.public_key_hex)
    assert critic.public_key_hex not in node.followed_curators
    assert node.notes_for(work_id) == []
    assert node.followed_notes() == []
    with pytest.raises(ValueError, match="blocked"):
        node.follow_curator(critic.public_key_hex)


def test_followed_notes_first_on_work(shelf):
    node, identity, work_id = shelf
    stranger = Identity.generate()
    friend = Identity.generate()
    node.publish_note(stranger, work_id, "Stranger, earlier.")
    node.publish_note(friend, work_id, "Friend, later.")
    # Chronological before following anyone (same second: by ID,
    # so just check both present), followed first after.
    assert len(node.notes_for(work_id)) == 2
    node.follow_curator(friend.public_key_hex)
    ordered = node.notes_for(work_id)
    assert ordered[0].text == "Friend, later."
    page = Reader(node).work_page(work_id).decode()
    assert "curator you follow" in page
    assert page.index("Friend, later.") < page.index(
        "Stranger, earlier.")


def test_following_page_across_works(shelf):
    node, identity, work_id = shelf
    record2 = node.add_work(BOOK2, identity, title="Second Book",
                            author="Some Author", format="txt")
    friend = Identity.generate()
    node.publish_note(friend, work_id, "On the first book.")
    node.publish_note(friend, record2.work_id, "On the second.")
    node.publish_collection(friend, "Friend's list", [work_id])
    node.follow_curator(friend.public_key_hex)
    assert len(node.followed_notes()) == 2
    assert len(node.followed_collections()) == 1
    page = Reader(node).following_page().decode()
    assert "Curators you follow" in page
    assert "On the first book." in page
    assert "On the second." in page
    assert "Arguable Book" in page and "Second Book" in page
    assert "Friend&#x27;s list" in page or "Friend's list" in page
    assert "never published" in page
    assert "claimed date" in page


def test_followed_curator_is_known_for_replication(shelf):
    node, _identity, _work_id = shelf
    friend = Identity.generate()
    assert friend.public_key_hex not in node._known_curators()
    node.follow_curator(friend.public_key_hex)
    assert friend.public_key_hex in node._known_curators()


def test_reader_follow_form_and_forged_token(shelf):
    node, identity, work_id = shelf
    friend = Identity.generate()
    node.publish_note(friend, work_id, "Worth following.")
    server, url = serve_reader_in_thread(node)
    try:
        host = urllib.parse.urlparse(url).netloc
        conn = http.client.HTTPConnection(host, timeout=10)
        conn.request("GET", f"/curator/{friend.public_key_hex}")
        page = conn.getresponse().read().decode()
        assert ">Follow</button>" in page
        token = re.search(
            r'name="token" value="([^"]+)"', page).group(1)
        body = urllib.parse.urlencode({
            "token": "forged", "action": "follow",
            "return_to": "/following"})
        conn.request(
            "POST", f"/follow/{friend.public_key_hex}", body,
            {"Content-Type": "application/x-www-form-urlencoded"})
        assert conn.getresponse().status == 403
        assert not node.is_following(friend.public_key_hex)
        body = urllib.parse.urlencode({
            "token": token, "action": "follow",
            "return_to": "https://evil.example/"})
        conn.request(
            "POST", f"/follow/{friend.public_key_hex}", body,
            {"Content-Type": "application/x-www-form-urlencoded"})
        response = conn.getresponse()
        response.read()
        assert response.status == 303
        # Open redirect refused: lands on this shelf's own page.
        assert response.getheader("Location") == "/following"
        assert node.is_following(friend.public_key_hex)
        conn.request("GET", "/following")
        page = conn.getresponse().read().decode()
        assert "Worth following." in page
        assert ">Unfollow</button>" in page
    finally:
        server.shutdown()
        server.server_close()


def test_cli_follow_parity(shelf, tmp_path, capsys):
    node, _identity, _work_id = shelf
    friend = Identity.generate()
    data = str(tmp_path / "shelf")
    assert cli_main(["--data", data, "follow", "add",
                     friend.public_key_hex]) == 0
    out = capsys.readouterr().out
    assert "Now following" in out and "never published" in out
    assert cli_main(["--data", data, "follow", "list"]) == 0
    assert friend.public_key_hex in capsys.readouterr().out
    assert cli_main(["--data", data, "follow", "remove",
                     friend.public_key_hex]) == 0
    assert "Unfollowed" in capsys.readouterr().out
    assert cli_main(["--data", data, "follow", "add",
                     "not-a-key"]) == 1
