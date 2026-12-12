"""Reading progress/bookmarks: local-only state, form-token guarded.

What someone reads is nobody else's business: progress is never
signed or synced, and the one state-changing reader route requires
a token other websites cannot read, so a page the operator visits
cannot rewrite their place in a book by posting to 127.0.0.1.
"""

import http.client
import json
import re
import urllib.parse

import pytest

from cypherlibrary import Identity, Node, ReadingState, serve_reader_in_thread
from cypherlibrary.reader import Reader

TEXT = "Capítulo um.\n".encode("utf-8")


@pytest.fixture()
def shelf(tmp_path):
    node = Node(name="shelf", path=tmp_path)
    record = node.add_work(TEXT, Identity.generate(),
                           title="Biblioteca Livre", author="Autora",
                           format="txt")
    return node, record


def request(base, method, path, body=None, host=None):
    conn = http.client.HTTPConnection(base.split("://", 1)[1], timeout=5)
    headers = {"Host": host} if host else {}
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    data = response.read()
    result = response.status, dict(response.getheaders()), data
    conn.close()
    return result


def token_from(page: bytes) -> str:
    return re.search(r'name="token" value="([0-9a-f]+)"',
                     page.decode()).group(1)


def test_progress_persists_and_normalizes(shelf, tmp_path):
    node, record = shelf
    state = ReadingState(tmp_path)
    entry = state.set(record.work_id, "want", 40, "  capítulo   12 ")
    assert (entry.status, entry.percent, entry.note) == \
        ("reading", 40, "capítulo 12")
    # Survives a restart (fresh object, same directory).
    assert ReadingState(tmp_path).get(record.work_id).percent == 40
    # Finishing and 100% agree with each other either way round.
    assert state.set(record.work_id, "finished", 40).percent == 100
    assert state.set(record.work_id, "reading", 100).status == "finished"
    assert state.clear(record.work_id) is True
    assert ReadingState(tmp_path).get(record.work_id) is None


def test_progress_validation_and_corrupt_state(shelf, tmp_path):
    _, record = shelf
    state = ReadingState(tmp_path)
    for status, percent in (("done", 10), ("reading", -1),
                            ("reading", 101), ("reading", True)):
        with pytest.raises(ValueError):
            state.set(record.work_id, status, percent)
    with pytest.raises(ValueError):
        state.set("not-an-id", "reading", 10)
    # A corrupt file or entry loses bookmarks, never crashes/books.
    (tmp_path / "reading.json").write_text("{not json", encoding="utf-8")
    assert ReadingState(tmp_path).entries == {}
    (tmp_path / "reading.json").write_text(json.dumps([
        {"work_id": record.work_id, "status": "reading", "percent": 10},
        {"work_id": record.work_id, "status": "reading", "percent": 999},
        {"work_id": "cl1-" + "0" * 64, "status": "bogus", "percent": 1},
        "junk",
    ]), encoding="utf-8")
    loaded = ReadingState(tmp_path)
    assert list(loaded.entries) == [record.work_id]
    assert loaded.get(record.work_id).percent == 10


def test_reader_shows_continue_reading_and_escapes_note(shelf):
    node, record = shelf
    reader = Reader(node)
    reader.reading.set(record.work_id, "reading", 40,
                       '<script>alert(1)</script>')
    home = reader.home().decode()
    assert "Continue reading" in home and "40% read" in home
    assert "<script>alert" not in home and "&lt;script&gt;" in home
    work = reader.work_page(record.work_id).decode()
    assert "Your progress: reading, 40%" in work
    assert 'action="/progress/' + record.work_id + '"' in work
    assert "never synced" in work


def test_post_progress_requires_token_and_redirects(shelf, tmp_path):
    node, record = shelf
    server, base = serve_reader_in_thread(node)
    try:
        _, _, page = request(base, "GET", f"/work/{record.work_id}")
        token = token_from(page)
        form = urllib.parse.urlencode({
            "status": "reading", "percent": "55", "note": "page 340",
            "return_to": "read",
        })
        # No token / wrong token: another website's form post.
        for body in (form, form + "&token=" + "0" * 32):
            status, _, _ = request(
                base, "POST", f"/progress/{record.work_id}", body)
            assert status == 403
        assert ReadingState(tmp_path).get(record.work_id) is None
        # The real form: saved, persisted, back to the reading page.
        status, headers, _ = request(
            base, "POST", f"/progress/{record.work_id}",
            form + f"&token={token}")
        assert status == 303
        assert headers["Location"] == f"/read/{record.work_id}"
        entry = ReadingState(tmp_path).get(record.work_id)
        assert (entry.status, entry.percent, entry.note) == \
            ("reading", 55, "page 340")
        # Invalid values and unknown works are refused, state intact.
        bad = urllib.parse.urlencode({
            "status": "reading", "percent": "999", "token": token})
        status, _, _ = request(
            base, "POST", f"/progress/{record.work_id}", bad)
        assert status == 400
        status, _, _ = request(
            base, "POST", "/progress/cl1-" + "0" * 64, bad)
        assert status == 404
        assert ReadingState(tmp_path).get(record.work_id).percent == 55
        # Rebound host cannot post either.
        status, _, _ = request(
            base, "POST", f"/progress/{record.work_id}",
            form + f"&token={token}", host="evil.example")
        assert status == 403
    finally:
        server.shutdown()


def test_progress_is_not_synced_or_exported(shelf):
    node, record = shelf
    Reader(node).reading.set(record.work_id, "reading", 40, "secret note")
    other = Node(name="other")
    other.sync_from(node)
    assert other.has_work(record.work_id)
    assert ReadingState(None).entries == {}
    from cypherlibrary import export_bundle
    bundle = export_bundle(node)
    if isinstance(bundle, bytes):
        bundle = bundle.decode("utf-8")
    else:
        bundle = json.dumps(bundle)
    assert "secret note" not in bundle and "reading" not in bundle
