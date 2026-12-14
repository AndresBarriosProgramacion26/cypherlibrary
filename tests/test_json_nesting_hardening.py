"""Adversarial JSON-nesting pass over every remaining ingest site.

Reproduced before the fix: deeply nested JSON (``[[[...]]]``)
raised an uncaught ``RecursionError`` — a traceback, not the
module's named refusal — in the fetch-list parser, the shared
blocklist parser, catalog-bundle import, backup-manifest restore,
the PCP mapping state, the reachability ``/info`` probe, the relay
request body and ``relay.json``, and a peer catalog (counted as a
failed peer, then re-raised as ``RecursionError`` when it was the
only peer). A value nested a few hundred levels inside an
otherwise valid peer directory also crashed later, in the
``asdict`` deep-copy canonicalisation runs, even though it parsed.

Now every site parses through one depth-capped helper
(``loads_bounded_json``, cap far above any shape the project
legitimately ingests and far below the parser's stack), so hostile
nesting becomes each module's normal refusal: its named error, a
not-a-shelf probe result, a counted failed peer, or a 400 from the
relay. ``relay.json`` is additionally size-capped before parsing,
like the other state files, instead of being read unbounded.
"""

import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.backup import MANIFEST_NAME, BackupError, restore_backup
from cypherlibrary.bundle import BundleError, import_bundle
from cypherlibrary.commons import verify_commons
from cypherlibrary.fetchlist import FetchListError, parse_fetch_list
from cypherlibrary.node import _rate_limit_wait
from cypherlibrary.peers import DirectoryError, parse_directory
from cypherlibrary.portmap import PortMapError, _load_pcp_state
from cypherlibrary.reachability import probe_address
from cypherlibrary.relay import (
    MAX_IDENTITIES_BYTES,
    Relay,
    RelayClient,
    RelayError,
    _request,
    load_or_create_relay_identity,
    make_relay_server,
    shelf_id_for_secret,
)
from cypherlibrary.statefile import (
    MAX_JSON_DEPTH,
    JsonNestingError,
    loads_bounded_json,
)
from cypherlibrary.trust import BlocklistError, parse_blocklist
from cypherlibrary.work import IntegrityError

# Past the parser's stack outright, and the sneakier depth that
# parses fine but used to crash recursive handling downstream.
BOMB = b"[" * 20_000 + b"]" * 20_000
DEEP = "[" * 600 + "]" * 600


def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _body_handler(body: bytes):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


# -- the shared helper ---------------------------------------------------


def test_helper_refuses_past_the_cap_and_keeps_normal_json():
    assert loads_bounded_json(b'{"a": [1, {"b": "c"}]}') == {
        "a": [1, {"b": "c"}]}
    at_cap = "[" * MAX_JSON_DEPTH + "]" * MAX_JSON_DEPTH
    assert loads_bounded_json(at_cap) is not None
    over_cap = "[" * (MAX_JSON_DEPTH + 1) + "]" * (MAX_JSON_DEPTH + 1)
    with pytest.raises(JsonNestingError, match="nested too deeply"):
        loads_bounded_json(over_cap)
    with pytest.raises(JsonNestingError):
        loads_bounded_json(BOMB)
    with pytest.raises(JsonNestingError):
        loads_bounded_json('{"a": ' + DEEP + "}")
    # Brackets inside a string are text, not nesting: a title full
    # of them must not be refused.
    title = "[" * 500 + "{" * 500
    assert loads_bounded_json(json.dumps({"title": title})) == {
        "title": title}
    # Malformed and non-UTF-8 input keep the parser's own errors.
    with pytest.raises(json.JSONDecodeError):
        loads_bounded_json(b"{not json")
    with pytest.raises(UnicodeDecodeError):
        loads_bounded_json(b'"\xff"')


# -- file-format parsers ---------------------------------------------------


def test_fetch_list_nested_json_is_a_named_refusal():
    with pytest.raises(FetchListError, match="nested too deeply"):
        parse_fetch_list(BOMB)
    nested_inside = (
        '{"format": "cypherlibrary-fetch-list/1", "works": '
        '[{"url": "https://example.org/a.txt", "title": ' + DEEP + "}]}"
    ).encode()
    with pytest.raises(FetchListError, match="nested too deeply"):
        parse_fetch_list(nested_inside)


def test_blocklist_nested_json_is_a_named_refusal():
    with pytest.raises(BlocklistError, match="not valid JSON"):
        parse_blocklist(BOMB)
    with pytest.raises(BlocklistError, match="not valid JSON"):
        parse_blocklist(BOMB.decode())
    nested_inside = (
        '{"format": "cypherlibrary-blocklist/1", "blocked": '
        + DEEP + "}"
    ).encode()
    with pytest.raises(BlocklistError, match="not valid JSON"):
        parse_blocklist(nested_inside)


def test_bundle_nested_json_is_a_named_refusal():
    with pytest.raises(BundleError, match="nested too deeply"):
        import_bundle(Node("shelf"), BOMB)
    nested_inside = (
        '{"format": "cypherlibrary-catalog-bundle/1", "records": '
        '[{"work_id": "cl1-' + "0" * 64 + '", "title": "t", "tags": '
        + DEEP + "}]}"
    ).encode()
    shelf = Node("shelf")
    with pytest.raises(BundleError, match="nested too deeply"):
        import_bundle(shelf, nested_inside)
    assert not shelf.records


def test_backup_manifest_nested_json_is_a_named_refusal(tmp_path):
    archive = tmp_path / "backup.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(MANIFEST_NAME, BOMB)
    with pytest.raises(BackupError, match="nested too deeply"):
        restore_backup(archive, tmp_path / "restored")
    nested_inside = (
        '{"format": "cypherlibrary-backup/1", "created_at": 0, '
        '"includes_keys": false, "files": [{"path": ' + DEEP + "}]}"
    ).encode()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(MANIFEST_NAME, nested_inside)
    with pytest.raises(BackupError, match="nested too deeply"):
        restore_backup(archive, tmp_path / "restored-2")
    assert not (tmp_path / "restored").exists()
    assert not (tmp_path / "restored-2").exists()


def test_pcp_state_nested_json_is_a_named_refusal(tmp_path):
    state = tmp_path / "pcp.json"
    state.write_bytes(BOMB)
    with pytest.raises(PortMapError, match="nested too deeply"):
        _load_pcp_state(state)
    state.write_text(
        '{"format": "x", "mappings": [{"gateway": ' + DEEP + "}]}",
        encoding="utf-8")
    with pytest.raises(PortMapError, match="nested too deeply"):
        _load_pcp_state(state)


def test_directory_nested_inside_entry_is_a_named_refusal():
    # This depth parses; it used to crash in the asdict deep-copy
    # behind directory verification.
    document = (
        '{"format": "cypherlibrary-peer-directory/1", "directory": '
        '{"name": "d", "announcements": [{"x": ' + DEEP + "}], "
        '"publisher": "' + "0" * 64 + '", "created_at": 0, '
        '"signature": "' + "0" * 128 + '"}}'
    ).encode()
    with pytest.raises(DirectoryError, match="nested too deeply"):
        parse_directory(document)


def test_commons_nested_inside_entry_is_reported_not_raised():
    document = (
        '{"format": "cypherlibrary-starter-commons/1", "works": '
        '[{"title": ' + DEEP + "}]}"
    ).encode()
    report = verify_commons(document)
    assert not report["ok"]
    assert any("nested too deeply" in p for p in report["problems"])


# -- peer answers ------------------------------------------------------------


def test_peer_catalog_nested_json_is_a_counted_failure():
    bad_server, bad_url = _serve(_body_handler(BOMB))
    origin = Node("origin")
    record = origin.add_work(b"good bytes", Identity.generate(),
                             title="Good")
    good_server, good_url = serve_in_thread(origin)
    try:
        # The only peer: its named error, not RecursionError.
        with pytest.raises(IntegrityError, match="nested too deeply"):
            Node("reader").sync_from_url(bad_url)
        # Beside a good peer: counted failed, the sync still lands.
        reader = Node("reader")
        report = reader.sync_from_urls([bad_url, good_url])
        assert report["peers_failed"] == 1
        assert reader.get_work(record.work_id) == b"good bytes"
    finally:
        bad_server.shutdown()
        bad_server.server_close()
        good_server.shutdown()
        good_server.server_close()


def test_peer_catalog_nested_inside_record_is_refused():
    catalog = (
        '{"records": [{"work_id": "cl1-' + "0" * 64
        + '", "title": "t", "tags": ' + DEEP + "}]}"
    ).encode()
    server, url = _serve(_body_handler(catalog))
    try:
        with pytest.raises(IntegrityError, match="nested too deeply"):
            Node("reader").sync_from_url(url)
    finally:
        server.shutdown()
        server.server_close()


def test_rate_limit_429_nested_body_falls_back_to_header():
    error = urllib.error.HTTPError(
        "http://peer.example", 429, "slow down",
        {"Retry-After": "1"}, io.BytesIO(BOMB))
    assert _rate_limit_wait(error) == 1.0
    error = urllib.error.HTTPError(
        "http://peer.example", 429, "slow down", {}, io.BytesIO(BOMB))
    assert _rate_limit_wait(error) is None


def test_probe_nested_info_is_not_a_shelf():
    class Response:
        def __init__(self, body):
            self._body = body

        def read(self, count=-1):
            return self._body[:count]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    for body in (
        BOMB,
        ('{"protocol": "cypherlibrary/0.1", "name": ' + DEEP + "}").encode(),
    ):
        result = probe_address(
            "http://shelf.example",
            opener=lambda request, timeout=None, body=body: Response(body))
        assert result.answered and not result.is_shelf


# -- relay -------------------------------------------------------------------


def test_relay_request_body_nested_json_gets_a_400():
    relay = Relay("operator-token", peer_wait=1, poll_wait=0.1)
    server = make_relay_server(relay, rate_limiter=False)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for path, body in (
            # Register bodies are capped at 4 KiB; this fits and
            # still nests far past the depth cap.
            ("/relay/register", b"[" * 2_000 + b"]" * 2_000),
            ("/relay/respond/" + "a" * 32, BOMB),
            ("/relay/register",
             ('{"shelf_id": ' + DEEP + "}").encode()),
        ):
            request = urllib.request.Request(
                url + path, data=body, method="POST",
                headers={"Authorization": "Bearer operator-token",
                         "Content-Type": "application/json"})
            with pytest.raises(urllib.error.HTTPError) as refused:
                urllib.request.urlopen(request, timeout=5)
            assert refused.value.code == 400
            assert b"not JSON" in refused.value.read()
        # The relay is unharmed: an honest registration still works.
        relay.register("operator-token", shelf_id_for_secret("s" * 40), "s" * 40)
    finally:
        server.shutdown()
        server.server_close()


def test_relay_answer_nested_or_non_object_is_a_failed_request(tmp_path):
    for body in (b"[" * 2_000 + b"]" * 2_000, b'["not", "an", "object"]'):
        server, url = _serve(_body_handler(body))
        try:
            with pytest.raises(ValueError):
                _request(url + "/relay/poll/" + "a" * 32, "secret")
            # Registration wraps that failure in its named error.
            client = RelayClient(Node("shelf"), url, "token", tmp_path,
                                 rate_limiter=False)
            with pytest.raises(RelayError, match="cannot register"):
                client.register()
        finally:
            server.shutdown()
            server.server_close()


def test_relay_identities_nested_and_oversized_fail_closed(tmp_path):
    identity_file = tmp_path / "relay.json"
    identity_file.write_bytes(BOMB)
    with pytest.raises(RelayError, match="nested too deeply"):
        load_or_create_relay_identity(tmp_path, "http://r.example")
    assert identity_file.read_bytes() == BOMB  # never overwritten

    oversized = json.dumps(
        {"http://r.example": {"shelf_id": "a" * 32,
                              "secret": "s" * MAX_IDENTITIES_BYTES}}
    ).encode()
    assert len(oversized) > MAX_IDENTITIES_BYTES
    identity_file.write_bytes(oversized)
    with pytest.raises(RelayError, match="larger than"):
        load_or_create_relay_identity(tmp_path, "http://r.example")
    assert identity_file.read_bytes() == oversized

    # A normal file still loads and stays stable.
    identity_file.unlink()
    first = load_or_create_relay_identity(tmp_path, "http://r.example")
    assert load_or_create_relay_identity(
        tmp_path, "http://r.example") == first
