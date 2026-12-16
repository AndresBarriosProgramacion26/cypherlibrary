"""Signed notes: comments and reviews bound to a work's hash.

Álesson asked for a space where people can write and comment. The
shape is the library's own: a note is a signed record about one
work, replicated like the catalog, with no central moderation —
each shelf keeps and shows what it chooses, and blocking a curator
hides their notes. The hostile cases are the point: forged or
tampered notes refused, spam bounded per work and per key, notes
about unknown works refused, blocked/revoked curators purged, and
the reader form guarded by the same token as upload.
"""

import http.client
import re
import urllib.parse

import pytest

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.bundle import export_bundle, import_bundle
from cypherlibrary.keystatements import KIND_REVOKE, KeyStatement
from cypherlibrary.node import (
    MAX_NOTES_PER_CURATOR_PER_WORK,
    MAX_NOTES_PER_WORK,
)
from cypherlibrary.notes import MAX_NOTE_TEXT, SignedNote
from cypherlibrary.reader import Reader

BOOK = b"Chapter one. A book worth arguing about.\n"


@pytest.fixture()
def shelf():
    node = Node(name="notes-shelf")
    identity = Identity.generate()
    record = node.add_work(BOOK, identity, title="Arguable Book",
                           author="Some Author", format="txt")
    return node, identity, record.work_id


def test_note_signs_verifies_and_tampering_fails(shelf):
    node, identity, work_id = shelf
    note = node.publish_note(identity, work_id, "A fine argument.",
                             kind="review", rating=4)
    assert note.verify()
    assert note.note_id.startswith("cl1note-")
    assert note.curator_pseudonym == identity.pseudonym
    assert node.notes_for(work_id) == [note]

    tampered = SignedNote.from_dict(note.to_dict())
    tampered.text = "A terrible argument."
    assert not tampered.verify()
    other = Node(name="other")
    other.sync_from(node)
    assert not other.add_note(tampered)

    forged = SignedNote(work_id=work_id, text="trust me",
                        curator=identity.public_key_hex,
                        created_at=note.created_at,
                        nonce="00" * 16, signature="00" * 64)
    assert not forged.verify()
    assert not other.add_note(forged)


def test_note_replicates_to_second_shelf_and_shows(shelf):
    node, identity, work_id = shelf
    node.publish_note(identity, work_id, "First!")
    node.publish_note(identity, work_id, "Second thoughts.",
                      kind="review", rating=5)
    other = Node(name="other")
    report = other.sync_from(node)
    assert report["notes"] == 2
    texts = [n.text for n in other.notes_for(work_id)]
    # Same claimed second: order between them is by note ID.
    assert sorted(texts) == ["First!", "Second thoughts."]
    page = Reader(other).work_page(work_id).decode()
    assert "Notes from readers" in page
    assert "First!" in page and "★★★★★" in page
    # Re-sync is a no-op for notes already held.
    assert other.sync_from(node)["notes"] == 0


def test_note_about_unknown_work_is_refused(shelf):
    node, identity, work_id = shelf
    stranger = Node(name="stranger")
    note = SignedNote(work_id=work_id, text="about a book you lack")
    note.sign_with(identity)
    assert not stranger.add_note(note)
    assert stranger.notes == {}
    with pytest.raises(ValueError, match="does not know that work"):
        stranger.publish_note(identity, work_id, "hello?")


def test_blocked_curator_notes_hidden_and_purged(shelf):
    node, identity, work_id = shelf
    node.publish_note(identity, work_id, "spam spam")
    other = Node(name="other")
    other.sync_from(node)
    assert len(other.notes_for(work_id)) == 1
    report = other.block_curator(identity.public_key_hex)
    assert report["notes_purged"] == 1
    assert other.notes_for(work_id) == []
    # And syncing again does not bring them back.
    other.sync_from(node)
    assert other.notes_for(work_id) == []


def test_revoked_curator_notes_purged(shelf):
    node, identity, work_id = shelf
    node.publish_note(identity, work_id, "before the fall")
    other = Node(name="other")
    other.sync_from(node)
    statement = KeyStatement(
        curator=identity.public_key_hex, kind=KIND_REVOKE)
    statement.sign_with(identity)
    report = other.add_key_statement(statement)
    assert report["accepted"] and report["notes_purged"] == 1
    assert other.notes_for(work_id) == []
    # A dead key cannot publish new notes here either.
    with pytest.raises(ValueError, match="revoked"):
        other.publish_note(identity, work_id, "from beyond")


def test_note_validation_bounds(shelf):
    node, identity, work_id = shelf
    with pytest.raises(ValueError, match="empty"):
        node.publish_note(identity, work_id, "   ")
    with pytest.raises(ValueError, match="longer than"):
        node.publish_note(identity, work_id, "x" * (MAX_NOTE_TEXT + 1))
    with pytest.raises(ValueError, match="only a review"):
        node.publish_note(identity, work_id, "hi", rating=3)
    for bad in (0, 6, True, "5"):
        note = SignedNote(work_id=work_id, text="hi", kind="review",
                          rating=bad)
        note.sign_with(identity)
        assert not note.verify()
    # Control / direction-override characters refused at ingest.
    note = SignedNote(work_id=work_id, text="bad \u202eevil")
    note.sign_with(identity)
    assert not note.verify()
    assert not node.add_note(note)


def test_per_curator_per_work_cap_bounds_spam(shelf):
    node, identity, work_id = shelf
    for i in range(MAX_NOTES_PER_CURATOR_PER_WORK):
        node.publish_note(identity, work_id, f"note {i}")
    with pytest.raises(ValueError, match="caps are full"):
        node.publish_note(identity, work_id, "one too many")
    # Another curator is unaffected by the first one's cap.
    other_identity = Identity.generate()
    node.publish_note(other_identity, work_id, "a different voice")
    assert len(node.notes_for(work_id)) == \
        MAX_NOTES_PER_CURATOR_PER_WORK + 1
    assert MAX_NOTES_PER_WORK > MAX_NOTES_PER_CURATOR_PER_WORK


def test_notes_persist_across_restart(tmp_path):
    path = tmp_path / "shelf"
    node = Node(name="persist", path=path)
    identity = Identity.generate()
    record = node.add_work(BOOK, identity, title="Arguable Book")
    node.publish_note(identity, record.work_id, "kept on disk")
    reopened = Node(name="persist", path=path)
    assert [n.text for n in reopened.notes_for(record.work_id)] == \
        ["kept on disk"]


def test_notes_travel_in_catalog_bundles(shelf):
    node, identity, work_id = shelf
    node.publish_note(identity, work_id, "by sneakernet")
    other = Node(name="other")
    report = import_bundle(other, export_bundle(node))
    assert report["notes"] == 1
    assert [n.text for n in other.notes_for(work_id)] == \
        ["by sneakernet"]


def test_reader_form_posts_signed_note_and_escapes_html(tmp_path):
    node = Node(name="reader-notes", path=tmp_path / "shelf")
    identity = Identity.generate()
    record = node.add_work(BOOK, identity, title="Arguable Book")
    server, base = serve_reader_in_thread(node)
    try:
        def request(method, path, body=None, headers=None):
            conn = http.client.HTTPConnection(
                base.split("://", 1)[1], timeout=10)
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            payload = response.read()
            result = response.status, dict(response.getheaders()), payload
            conn.close()
            return result

        status, _, body = request("GET", f"/work/{record.work_id}")
        page = body.decode()
        assert status == 200
        assert "Write a note" in page
        assert "<script" not in page.lower()
        token = re.search(
            r'name="token" value="([0-9a-f]+)"', page).group(1)

        form = urllib.parse.urlencode({
            "token": "forged", "kind": "comment",
            "text": "cross-site spam"}).encode()
        status, _, _ = request(
            "POST", f"/note/{record.work_id}", body=form,
            headers={"Content-Type":
                     "application/x-www-form-urlencoded"})
        assert status == 403
        assert node.notes == {}

        form = urllib.parse.urlencode({
            "token": token, "kind": "review", "rating": "5",
            "text": "Loved it <script>alert(1)</script>"}).encode()
        status, headers, _ = request(
            "POST", f"/note/{record.work_id}", body=form,
            headers={"Content-Type":
                     "application/x-www-form-urlencoded"})
        assert status == 303
        assert headers["Location"].startswith(
            f"/work/{record.work_id}?noted=1")
        notes = node.notes_for(record.work_id)
        assert len(notes) == 1 and notes[0].verify()
        assert notes[0].rating == 5

        status, _, body = request("GET", headers["Location"])
        page = body.decode()
        assert "Your note was signed" in page
        assert "Loved it" in page
        assert "<script>alert" not in page
        assert "&lt;script&gt;" in page

        # Oversized note: friendly refusal, nothing stored.
        form = urllib.parse.urlencode({
            "token": token, "kind": "comment",
            "text": "x" * (MAX_NOTE_TEXT + 1)}).encode()
        status, _, body = request(
            "POST", f"/note/{record.work_id}", body=form,
            headers={"Content-Type":
                     "application/x-www-form-urlencoded"})
        assert status == 400
        assert "did not post" in body.decode()
        assert len(node.notes) == 1
    finally:
        server.shutdown()
