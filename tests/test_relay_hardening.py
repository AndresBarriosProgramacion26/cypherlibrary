"""Relay adversarial hardening: the relay is reachable by anyone,
so hostile field types must be refused (not crash a handler),
handler threads must be bounded (peer waits and long-polls hold
theirs), and the shelf-secret file must stay owner-only and
survive a crash mid-write."""

import json
import os
import stat
import threading
import urllib.error
import urllib.request

import pytest

from cypherlibrary.relay import (
    HANDLER_TIMEOUT_SECONDS,
    Relay,
    RelayError,
    load_or_create_relay_identity,
    make_relay_server,
    shelf_id_for_secret,
)

TOKEN = "operator-token"
SECRET = "s" * 40
SHELF = shelf_id_for_secret(SECRET)


def test_hostile_field_types_are_refused_not_crashed():
    relay = Relay(TOKEN)
    for token, shelf_id, secret in (
            (TOKEN, 123, SECRET),          # shelf id not a string
            (TOKEN, ["a" * 32], SECRET),
            (123, SHELF, SECRET),          # token not a string
            ("tökén", SHELF, SECRET),      # non-ASCII bearer
            (TOKEN, SHELF, 123),           # secret not a string
            (TOKEN, None, SECRET),
    ):
        with pytest.raises(RelayError):
            relay.register(token, shelf_id, secret)
    relay.register(TOKEN, SHELF, SECRET)
    with pytest.raises(RelayError):
        relay.poll(123, SECRET)
    with pytest.raises(RelayError):
        relay.poll(SHELF, 123)
    with pytest.raises(RelayError):
        relay.peer_request(123, "/catalog")
    with pytest.raises(RelayError):
        relay.peer_request(SHELF, 123)
    for request_id, status, body in (
            (123, 200, b"x"),              # request id not a string
            ("c" * 32, 200.0, b"x"),       # float status
            ("c" * 32, True, b"x"),        # bool status
            ("c" * 32, "200", b"x"),       # string status
            ("c" * 32, 200, "not bytes"),
    ):
        with pytest.raises(RelayError):
            relay.respond(SHELF, SECRET, request_id, status, body)


def test_non_ascii_operator_token_still_works():
    relay = Relay("tökén-ç")
    relay.register("tökén-ç", SHELF, SECRET)
    with pytest.raises(RelayError):
        relay.register("tökén-x", shelf_id_for_secret("u" * 40), "u" * 40)


@pytest.fixture()
def relay_server():
    relay = Relay(TOKEN, peer_wait=5, poll_wait=2)
    relay.register(TOKEN, SHELF, SECRET)
    server = make_relay_server(relay, rate_limiter=False,
                               max_concurrent_requests=2)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _post(url, payload, token=TOKEN):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def test_hostile_json_over_http_gets_400_not_a_dropped_handler(relay_server):
    _, url = relay_server
    assert _post(f"{url}/relay/register",
                 {"shelf_id": 123, "secret": SECRET}) == 400
    assert _post(f"{url}/relay/register",
                 {"shelf_id": "b" * 32, "secret": 123}) == 400
    assert _post(f"{url}/relay/respond/{SHELF}",
                 {"request_id": 123, "status": 200,
                  "body_b64": "eA=="}, token=SECRET) == 400
    assert _post(f"{url}/relay/respond/{SHELF}",
                 {"request_id": "c" * 32, "status": 200.0,
                  "body_b64": "eA=="}, token=SECRET) == 400
    # The relay is still answering afterwards.
    assert _post(f"{url}/relay/register",
                 {"shelf_id": shelf_id_for_secret("u" * 40),
                  "secret": "u" * 40}) == 200
    # An id that does not derive from the presented secret is
    # refused even with the operator token.
    assert _post(f"{url}/relay/register",
                 {"shelf_id": "b" * 32, "secret": SECRET}) == 400


def test_handler_threads_are_bounded(relay_server):
    server, url = relay_server
    assert server.RequestHandlerClass.timeout == HANDLER_TIMEOUT_SECONDS
    results = []

    def poll():
        request = urllib.request.Request(
            f"{url}/relay/poll/{SHELF}",
            headers={"Authorization": f"Bearer {SECRET}"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                results.append(response.status)
        except urllib.error.HTTPError as error:
            results.append(error.code)

    polls = [threading.Thread(target=poll, daemon=True)
             for _ in range(2)]
    for thread in polls:
        thread.start()
    # Both handler slots are held by the long-polls (poll_wait=2s);
    # a third request is refused with 503, not given a new thread.
    import time
    time.sleep(0.5)
    request = urllib.request.Request(f"{url}/s/{SHELF}/info")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            third = response.status
    except urllib.error.HTTPError as error:
        third = error.code
    assert third == 503
    for thread in polls:
        thread.join(timeout=10)
    assert sorted(results) == [204, 204]


def test_identity_file_permissions_are_tightened_on_load(tmp_path):
    first = load_or_create_relay_identity(tmp_path, "http://r.example")
    os.chmod(tmp_path / "relay.json", 0o644)
    assert load_or_create_relay_identity(
        tmp_path, "http://r.example") == first
    mode = stat.S_IMODE(os.stat(tmp_path / "relay.json").st_mode)
    assert mode == 0o600


def test_identity_write_is_atomic_and_leaves_no_temp(tmp_path):
    first = load_or_create_relay_identity(tmp_path, "http://r.example")
    second = load_or_create_relay_identity(tmp_path, "http://x.example")
    assert first != second
    stored = json.loads((tmp_path / "relay.json").read_text())
    assert stored["http://r.example"]["shelf_id"] == first[0]
    assert stored["http://x.example"]["shelf_id"] == second[0]
    assert [name for name in os.listdir(tmp_path)
            if name != "relay.json"] == []
    mode = stat.S_IMODE(os.stat(tmp_path / "relay.json").st_mode)
    assert mode == 0o600


def test_identity_entry_with_wrong_types_fails_closed(tmp_path):
    (tmp_path / "relay.json").write_text(json.dumps(
        {"http://r.example": {"shelf_id": SHELF, "secret": 1234567890}}))
    with pytest.raises(RelayError):
        load_or_create_relay_identity(tmp_path, "http://r.example")
