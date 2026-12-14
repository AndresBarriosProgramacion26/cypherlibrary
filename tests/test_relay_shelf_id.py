"""Relay shelf-id ownership: the id is derived from the secret, so
claiming an announced address requires a secret that hashes to it.
Before this, the id was random and the relay only remembered the
secret while the shelf stayed registered — after the idle prune
(or a relay restart) anyone holding the shared registration token
could re-register a known shelf id with their own secret and take
over the address peers already knew (reproduced)."""

import json
import os
import stat

import pytest

from cypherlibrary.relay import (
    SHELF_IDLE_SECONDS,
    Relay,
    RelayError,
    load_or_create_relay_identity,
    shelf_id_for_secret,
)

TOKEN = "operator-token"
SECRET = "s" * 40
OTHER = "t" * 40


def test_id_is_derived_and_stable():
    assert shelf_id_for_secret(SECRET) == shelf_id_for_secret(SECRET)
    assert shelf_id_for_secret(SECRET) != shelf_id_for_secret(OTHER)
    assert len(shelf_id_for_secret(SECRET)) == 32


def test_mismatched_id_is_refused_even_with_the_token():
    relay = Relay(TOKEN)
    with pytest.raises(RelayError, match="does not match"):
        relay.register(TOKEN, "a" * 32, SECRET)
    with pytest.raises(RelayError, match="does not match"):
        relay.register(TOKEN, shelf_id_for_secret(SECRET), OTHER)


def test_id_cannot_be_stolen_after_idle_prune():
    relay = Relay(TOKEN)
    shelf_id = shelf_id_for_secret(SECRET)
    relay.register(TOKEN, shelf_id, SECRET)
    relay._shelves[shelf_id].last_seen -= SHELF_IDLE_SECONDS + 1
    with pytest.raises(RelayError):
        relay.register(TOKEN, shelf_id, OTHER)
    # The owner re-registers the same id with the same secret.
    relay.register(TOKEN, shelf_id, SECRET)


def test_id_cannot_be_stolen_after_relay_restart():
    shelf_id = shelf_id_for_secret(SECRET)
    Relay(TOKEN).register(TOKEN, shelf_id, SECRET)
    restarted = Relay(TOKEN)  # in-memory state: forgets every shelf
    with pytest.raises(RelayError):
        restarted.register(TOKEN, shelf_id, OTHER)
    restarted.register(TOKEN, shelf_id, SECRET)


def test_minted_identity_derives_its_id(tmp_path):
    shelf_id, secret = load_or_create_relay_identity(
        tmp_path, "http://r.example")
    assert shelf_id == shelf_id_for_secret(secret)


def test_legacy_identity_moves_once_keeping_its_secret(tmp_path):
    legacy = {"http://r.example": {"shelf_id": "a" * 32,
                                   "secret": SECRET},
              "http://x.example": {"shelf_id": "b" * 32,
                                   "secret": OTHER}}
    (tmp_path / "relay.json").write_text(json.dumps(legacy))
    os.chmod(tmp_path / "relay.json", 0o644)
    shelf_id, secret = load_or_create_relay_identity(
        tmp_path, "http://r.example")
    assert secret == SECRET
    assert shelf_id == shelf_id_for_secret(SECRET)
    # Persisted, owner-only, other relays untouched, stable after.
    stored = json.loads((tmp_path / "relay.json").read_text())
    assert stored["http://r.example"]["shelf_id"] == shelf_id
    assert stored["http://x.example"] == legacy["http://x.example"]
    mode = stat.S_IMODE(os.stat(tmp_path / "relay.json").st_mode)
    assert mode == 0o600
    assert load_or_create_relay_identity(
        tmp_path, "http://r.example") == (shelf_id, SECRET)
    # And the moved identity registers; the old id claims nothing.
    relay = Relay(TOKEN)
    relay.register(TOKEN, shelf_id, SECRET)
    with pytest.raises(RelayError):
        relay.register(TOKEN, "a" * 32, OTHER)
