"""Write and publish your own text from the reader (stage 3).

The text must land as a real work through the identical add path
an uploaded book takes -- content-addressed, signed, searchable,
readable, replicable -- and a refused draft must come back whole:
the reader never eats someone's writing. Editing is a new work
linked as a new edition, never in-place mutation.
"""

import http.client
import re
from urllib.parse import quote, urlencode

import pytest

from cypherlibrary import Node, serve_reader_in_thread
from cypherlibrary.reader import MAX_WRITE_TEXT_CHARS
from cypherlibrary.work import work_id_for

TEXT = "# Capítulo um\n\nEra uma vez uma biblioteca guardada por todos.\n"


@pytest.fixture()
def shelf(tmp_path):
    node = Node(name="write-shelf", path=tmp_path / "shelf")
    server, base = serve_reader_in_thread(node)
    yield node, base
    server.shutdown()


def request(base, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection(base.split("://", 1)[1], timeout=10)
    conn.request(method, path, body=body, headers=headers or {})
    response = conn.getresponse()
    payload = response.read()
    result = response.status, dict(response.getheaders()), payload
    conn.close()
    return result


def token_from(base):
    status, _, body = request(base, "GET", "/write")
    assert status == 200
    match = re.search(rb'name="token" value="([0-9a-f]+)"', body)
    assert match, "write page carries the form token"
    return match.group(1).decode(), body.decode()


def post_write(base, fields):
    return request(
        base, "POST", "/write", body=urlencode(fields).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"})


def publish(base, token, **overrides):
    fields = {
        "token": token, "title": "A Biblioteca de Todos",
        "author": "", "language": "pt",
        "license_choice": "CC BY 4.0", "license_custom": "",
        "tags": "conto, biblioteca", "edition_of": "", "text": TEXT,
    }
    fields.update(overrides)
    return post_write(base, fields)


def test_write_button_and_form_are_visible(shelf):
    _, base = shelf
    status, _, body = request(base, "GET", "/")
    assert status == 200
    assert '<a href="/write">Write</a>' in body.decode()
    _, page = token_from(base)
    assert "<textarea" in page
    assert "Publish on my shelf" in page
    assert f"{MAX_WRITE_TEXT_CHARS:,} characters" in page
    assert "cannot be edited in place" in page
    assert "no feed, no subscription" in page
    assert "<script" not in page.lower()
    # Author is prefilled with the shelf pseudonym.
    assert re.search(r'name="author"[^>]*value="curator-[0-9a-f]+"', page)


def test_publish_lands_on_work_page_searchable_and_readable(shelf):
    node, base = shelf
    token, _ = token_from(base)
    status, headers, _ = publish(base, token)
    assert status == 303
    work_id = work_id_for(TEXT.encode("utf-8"))
    assert headers["Location"] == f"/work/{work_id}?published=1"
    records = node.records_for(work_id)
    assert len(records) == 1
    record = records[0]
    assert record.title == "A Biblioteca de Todos"
    assert record.format == "md"
    assert record.license == "CC BY 4.0"
    assert record.provenance == "Written in the LIV reader"
    assert record.validate()
    # Searchable by title and by words inside the text.
    for query, suffix in (("Biblioteca de Todos", ""),
                          ("guardada", "&full=1")):
        status, _, body = request(
            base, "GET", f"/search?q={quote(query)}{suffix}")
        assert status == 200
        assert "A Biblioteca de Todos" in body.decode()
    # Readable in place, and the work page carries the notice.
    status, _, body = request(base, "GET", f"/work/{work_id}?published=1")
    assert "Published on your shelf" in body.decode()
    status, _, body = request(base, "GET", f"/read/{work_id}")
    assert status == 200
    assert "Era uma vez" in body.decode()


def test_crlf_text_hashes_as_lf(shelf):
    node, base = shelf
    token, _ = token_from(base)
    status, headers, _ = publish(
        base, token, text=TEXT.replace("\n", "\r\n"))
    assert status == 303
    assert work_id_for(TEXT.encode("utf-8")) in headers["Location"]


def test_republishing_same_text_is_already_held(shelf):
    node, base = shelf
    token, _ = token_from(base)
    publish(base, token)
    status, headers, _ = publish(base, token)
    assert status == 303
    assert headers["Location"].endswith("?already=1")
    assert len(node.records_for(work_id_for(TEXT.encode()))) == 1


def test_validation_failure_preserves_the_draft(shelf):
    node, base = shelf
    token, _ = token_from(base)
    status, _, body = publish(base, token, title="")
    assert status == 400
    page = body.decode()
    assert "give your text a title" in page
    assert "Era uma vez uma biblioteca" in page  # draft intact
    assert not node.records
    status, _, body = publish(base, token, text="   \n")
    assert status == 400
    assert "the text is empty" in body.decode()
    assert not node.records


def test_oversized_text_refused_with_draft_back(shelf):
    node, base = shelf
    token, _ = token_from(base)
    big = "palavra " * (MAX_WRITE_TEXT_CHARS // 8 + 10)
    status, _, body = publish(base, token, text=big)
    assert status == 400
    assert "characters" in body.decode()
    assert not node.records


def test_forged_token_cannot_publish(shelf):
    node, base = shelf
    status, _, _ = publish(base, "0" * 64)
    assert status == 403
    assert not node.records


def test_xss_in_title_and_text_is_escaped(shelf):
    node, base = shelf
    token, _ = token_from(base)
    payload = "<script>alert(1)</script>"
    status, headers, _ = publish(
        base, token, title=payload, text=f"antes {payload} depois\n")
    assert status == 303
    work_id = headers["Location"].split("/")[2].split("?")[0]
    for path in (f"/work/{work_id}", f"/read/{work_id}", "/"):
        status, _, body = request(base, "GET", path)
        assert payload not in body.decode(), path
    # And a refused draft redisplays escaped too.
    status, _, body = publish(base, token, title="", text=payload)
    assert status == 400
    assert payload not in body.decode()


def test_new_edition_links_to_the_old_work(shelf):
    node, base = shelf
    token, _ = token_from(base)
    _, headers, _ = publish(base, token)
    first_id = headers["Location"].split("/")[2].split("?")[0]
    # The work page offers the new-edition path, prefilled.
    status, _, body = request(base, "GET", f"/work/{first_id}")
    assert f"/write?edition_of={first_id}" in body.decode()
    status, _, body = request(
        base, "GET", f"/write?edition_of={first_id}")
    page = body.decode()
    assert 'value="A Biblioteca de Todos"' in page
    assert f'value="{first_id}"' in page
    revised = TEXT + "\nCapítulo dois, revisto.\n"
    status, headers, _ = publish(
        base, token, text=revised, edition_of=first_id)
    assert status == 303
    second_id = work_id_for(revised.encode("utf-8"))
    assert second_id != first_id
    record = node.records_for(second_id)[0]
    assert record.edition_of == first_id
    linked = {r.work_id for r in node.editions_of(first_id)}
    assert second_id in linked
    # The old edition is untouched.
    assert node.records_for(first_id)[0].edition_of == ""


def test_edition_link_to_unknown_work_refused_draft_kept(shelf):
    node, base = shelf
    token, _ = token_from(base)
    status, _, body = publish(
        base, token, edition_of="cl1-" + "0" * 64)
    assert status == 400
    assert "names no work this shelf knows" in body.decode()
    assert "Era uma vez" in body.decode()
    assert not node.records


def test_published_text_replicates_to_a_second_shelf(shelf, tmp_path):
    node, base = shelf
    token, _ = token_from(base)
    publish(base, token)
    other = Node(name="second", path=tmp_path / "second")
    other.sync_from(node)
    work_id = work_id_for(TEXT.encode("utf-8"))
    assert other.records_for(work_id)
    assert other.has_work(work_id)
