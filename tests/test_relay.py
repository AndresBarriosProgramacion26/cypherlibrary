"""Relay serving: a shelf behind carrier-grade NAT dials out to a
relay, and peers sync from the relay address with the same verified
answers a direct shelf gives. The relay can withhold but not forge,
registration is token-gated, and a shelf id cannot be stolen."""

import json
import os
import stat
import threading
import urllib.error
import urllib.request

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.relay import (
    Relay,
    RelayClient,
    RelayError,
    load_or_create_relay_identity,
    make_relay_server,
    shelf_id_for_secret,
)

DATA = b"A relayed document, copied many times over. " * 40
TOKEN = "operator-shared-token"


def seeded_node(name="origin"):
    node = Node(name)
    record = node.add_work(
        DATA, Identity.generate(), title="Relayed Work",
        author="A. Writer", format="txt", chunk_size=128)
    return node, record


@pytest.fixture()
def relay_url():
    relay = Relay(TOKEN, peer_wait=5, poll_wait=0.2)
    server = make_relay_server(relay, rate_limiter=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def run_client(node, relay_url, tmp_path):
    client = RelayClient(node, relay_url, TOKEN, tmp_path,
                         rate_limiter=False)
    client.register()  # before any peer asks; run() re-registers
    thread = threading.Thread(target=client.run, daemon=True)
    thread.start()
    return client


def test_peer_syncs_a_work_through_the_relay(relay_url, tmp_path):
    origin, record = seeded_node()
    client = run_client(origin, relay_url, tmp_path)
    reader = Node("reader")
    report = reader.sync_from_url(client.peer_url)
    assert report["peers_failed"] == 0
    assert reader.get_work(record.work_id) == DATA
    client.stop()


def test_relay_serves_the_same_answers_as_direct(relay_url, tmp_path):
    origin, _ = seeded_node()
    client = run_client(origin, relay_url, tmp_path)
    with urllib.request.urlopen(
            f"{client.peer_url}/info", timeout=5) as response:
        info = json.loads(response.read())
    assert info["name"] == "origin"
    assert info["protocol"] == "cypherlibrary/0.1"
    client.stop()


def test_registration_needs_the_operator_token(relay_url, tmp_path):
    origin, _ = seeded_node()
    client = RelayClient(origin, relay_url, "wrong-token", tmp_path,
                         rate_limiter=False)
    with pytest.raises(RelayError):
        client.register()


def test_shelf_id_cannot_be_stolen_with_another_secret():
    relay = Relay(TOKEN)
    shelf_id = shelf_id_for_secret("s" * 40)
    relay.register(TOKEN, shelf_id, "s" * 40)
    relay.register(TOKEN, shelf_id, "s" * 40)  # same secret: fine
    with pytest.raises(RelayError):
        relay.register(TOKEN, shelf_id, "t" * 40)
    with pytest.raises(RelayError):
        relay.poll(shelf_id, "t" * 40)


def test_peer_paths_are_allowlisted():
    relay = Relay(TOKEN, peer_wait=0.1, poll_wait=0.1)
    shelf_id = shelf_id_for_secret("s" * 40)
    relay.register(TOKEN, shelf_id, "s" * 40)
    for path in ("/admin", "/chunk/../catalog", "/catalog?x=1",
                 "/chunk/not-hex", "/relay/poll/" + shelf_id):
        with pytest.raises(RelayError):
            relay.peer_request(shelf_id, path)
    with pytest.raises(RelayError):
        relay.peer_request("c" * 32, "/catalog")  # unknown shelf


def test_unanswered_shelf_fails_honestly_not_fabricated():
    relay = Relay(TOKEN, peer_wait=0.2, poll_wait=0.1)
    shelf_id = shelf_id_for_secret("s" * 40)
    relay.register(TOKEN, shelf_id, "s" * 40)
    with pytest.raises(RelayError, match="did not answer"):
        relay.peer_request(shelf_id, "/catalog")


def test_identity_is_stable_owner_only_and_per_relay(tmp_path):
    first = load_or_create_relay_identity(tmp_path, "http://r.example")
    again = load_or_create_relay_identity(tmp_path, "http://r.example/")
    other = load_or_create_relay_identity(tmp_path, "http://x.example")
    assert first == again
    assert other != first
    mode = stat.S_IMODE(os.stat(tmp_path / "relay.json").st_mode)
    assert mode == 0o600


def test_corrupt_identity_fails_closed(tmp_path):
    (tmp_path / "relay.json").write_text("{not json")
    with pytest.raises(RelayError):
        load_or_create_relay_identity(tmp_path, "http://r.example")


def test_tampered_relay_answer_fails_verification(relay_url, tmp_path):
    # A relay that rewrites chunk bytes cannot make the reader pin
    # them: the chunk hash check is the reader's, not the relay's.
    origin, record = seeded_node()

    class Tampering(Node):
        def handle_get(self, path):
            status, payload = super().handle_get(path)
            if path.startswith("/chunk/") and status == 200:
                import base64
                payload = dict(payload)
                payload["data_b64"] = base64.b64encode(
                    b"forged bytes").decode()
            return status, payload

    evil = Tampering("evil")
    evil.records, evil.manifests, evil.chunks = (
        origin.records, origin.manifests, origin.chunks)
    client = run_client(evil, relay_url, tmp_path)
    reader = Node("reader")
    reader.sync_from_url(client.peer_url)
    assert not reader.has_work(record.work_id)
    client.stop()
