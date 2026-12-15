"""Rendezvous/signaling: signed presence, sealed introductions.

The server is a carrier, not an authority: it cannot forge a
presence, cannot read an introduction, and hands introductions
only to the targeted key proving itself with a fresh signed proof.
"""

import json
import threading
import unittest
import urllib.error
import urllib.request

from cypherlibrary.identity import Identity
from cypherlibrary.punchinvite import create_invite
from cypherlibrary.rendezvous import (
    RendezvousError,
    RendezvousStore,
    create_fetch_proof,
    create_presence,
    fetch_introductions_report,
    lookup_presence,
    make_rendezvous_server,
    open_introduction,
    parse_presence,
    post_introduction,
    post_presence,
    seal_introduction,
)

NOW = 1_800_000_000


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.shelf = Identity.generate()

    def test_presence_round_trip_and_tamper_refused(self):
        presence = create_presence(
            self.shelf, "203.0.113.7:40000", minutes=60, now=NOW)
        parsed = parse_presence(presence.to_dict(), now=NOW + 10)
        self.assertEqual(parsed.address, "203.0.113.7:40000")
        self.assertEqual(parsed.key, self.shelf.public_key_hex)
        tampered = presence.to_dict()
        tampered["address"] = "203.0.113.8:40000"
        with self.assertRaises(RendezvousError):
            parse_presence(tampered, now=NOW + 10)
        tampered = presence.to_dict()
        tampered["encryption_key"] = "00" * 32
        with self.assertRaises(RendezvousError):
            parse_presence(tampered, now=NOW + 10)

    def test_expired_future_and_overlong_presence_refused(self):
        presence = create_presence(
            self.shelf, "203.0.113.7:40000", minutes=60, now=NOW)
        with self.assertRaises(RendezvousError):
            parse_presence(presence.to_dict(), now=NOW + 3601)
        with self.assertRaises(RendezvousError):
            parse_presence(presence.to_dict(), now=NOW - 3600)
        with self.assertRaises(RendezvousError):
            create_presence(self.shelf, "203.0.113.7:40000",
                            minutes=1441, now=NOW)
        with self.assertRaises(RendezvousError):
            create_presence(self.shelf, "224.0.0.1:40000", now=NOW)

    def test_store_refuses_rollback_and_conflicting_presence(self):
        store = RendezvousStore()
        newer = create_presence(self.shelf, "203.0.113.7:40000",
                                now=NOW + 100)
        older = create_presence(self.shelf, "203.0.113.9:40000", now=NOW)
        store.post_presence(newer.to_dict(), now=NOW + 100)
        with self.assertRaises(RendezvousError):
            store.post_presence(older.to_dict(), now=NOW + 100)
        # Idempotent repost of the same presence is fine.
        store.post_presence(newer.to_dict(), now=NOW + 100)
        conflict = create_presence(self.shelf, "203.0.113.8:40000",
                                   now=NOW + 100)
        with self.assertRaises(RendezvousError):
            store.post_presence(conflict.to_dict(), now=NOW + 100)
        self.assertIsNone(store.get_presence(
            self.shelf.public_key_hex, now=NOW + 100 + 3601))


class IntroductionTests(unittest.TestCase):
    def setUp(self):
        self.shelf = Identity.generate()
        self.reader = Identity.generate()
        self.presence = create_presence(
            self.shelf, "203.0.113.7:40000", minutes=60, now=NOW)
        self.invite = create_invite(
            self.reader, "198.51.100.9:50000", minutes=30, now=NOW)

    def test_sealed_introduction_opens_only_for_the_shelf(self):
        envelope = seal_introduction(self.presence, self.invite)
        # The envelope the server stores carries neither the token
        # nor the reader's address or key in the clear.
        wire = json.dumps(envelope)
        self.assertNotIn(self.invite.token, wire)
        self.assertNotIn("198.51.100.9", wire)
        self.assertNotIn(self.reader.public_key_hex, wire)
        opened = open_introduction(self.shelf, envelope, now=NOW + 10)
        self.assertEqual(opened.token, self.invite.token)
        self.assertEqual(opened.address, "198.51.100.9:50000")
        self.assertEqual(opened.inviter, self.reader.public_key_hex)
        stranger = Identity.generate()
        with self.assertRaises(RendezvousError):
            open_introduction(stranger, envelope, now=NOW + 10)

    def test_tampered_sealed_contents_refused(self):
        envelope = seal_introduction(self.presence, self.invite)
        sealed = bytearray(bytes.fromhex(envelope["sealed"]))
        sealed[-1] ^= 1
        envelope["sealed"] = sealed.hex()
        with self.assertRaises(RendezvousError):
            open_introduction(self.shelf, envelope, now=NOW + 10)

    def test_fetch_proof_gates_and_consumes_introductions(self):
        store = RendezvousStore()
        store.post_presence(self.presence.to_dict(), now=NOW)
        envelope = seal_introduction(self.presence, self.invite)
        store.post_introduction(
            self.shelf.public_key_hex, envelope, now=NOW)
        # Another key's proof fetches nothing of the shelf's.
        with self.assertRaises(RendezvousError):
            store.fetch_introductions(
                self.shelf.public_key_hex,
                create_fetch_proof(self.reader, now=NOW), now=NOW)
        # A stale proof is refused.
        with self.assertRaises(RendezvousError):
            store.fetch_introductions(
                self.shelf.public_key_hex,
                create_fetch_proof(self.shelf, now=NOW - 3600), now=NOW)
        proof = create_fetch_proof(self.shelf, now=NOW)
        got = store.fetch_introductions(
            self.shelf.public_key_hex, proof, now=NOW)
        self.assertEqual(len(got), 1)
        # Fetching consumed the queue, and the nonce cannot replay.
        with self.assertRaises(RendezvousError):
            store.fetch_introductions(
                self.shelf.public_key_hex, proof, now=NOW)
        self.assertEqual(store.fetch_introductions(
            self.shelf.public_key_hex,
            create_fetch_proof(self.shelf, now=NOW), now=NOW), [])


class RendezvousHttpTests(unittest.TestCase):
    def setUp(self):
        self.server = make_rendezvous_server(
            RendezvousStore(), host="127.0.0.1", port=0,
            rate_limiter=False)
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.shelf = Identity.generate()
        self.reader = Identity.generate()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_end_to_end_announce_lookup_introduce_fetch(self):
        import time
        now = int(time.time())
        presence = create_presence(
            self.shelf, "203.0.113.7:40000", minutes=60, now=now)
        post_presence(self.url, presence)
        looked_up = lookup_presence(
            self.url, self.shelf.public_key_hex)
        self.assertEqual(looked_up.address, "203.0.113.7:40000")
        invite = create_invite(
            self.reader, "198.51.100.9:50000", minutes=30, now=now)
        post_introduction(
            self.url, seal_introduction(looked_up, invite))
        invites, refused = fetch_introductions_report(
            self.url, self.shelf)
        self.assertEqual(refused, 0)
        self.assertEqual(len(invites), 1)
        self.assertEqual(invites[0].token, invite.token)
        self.assertEqual(invites[0].inviter,
                         self.reader.public_key_hex)
        # Consumed: a second fetch finds nothing waiting.
        invites, refused = fetch_introductions_report(
            self.url, self.shelf)
        self.assertEqual((invites, refused), ([], 0))

    def test_lookup_unknown_key_and_no_listing(self):
        with self.assertRaises(RendezvousError):
            lookup_presence(self.url, self.shelf.public_key_hex)
        for path in ("/presence", "/presences", "/introductions"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(self.url + path, timeout=5)
            self.assertEqual(caught.exception.code, 404)

    def test_forged_presence_post_refused(self):
        import time
        presence = create_presence(
            self.shelf, "203.0.113.7:40000", minutes=60,
            now=int(time.time()))
        forged = presence.to_dict()
        forged["address"] = "203.0.113.99:40000"
        with self.assertRaises(RendezvousError):
            post_presence(self.url, type(presence)(**{
                **presence.__dict__, "address": forged["address"]}))


if __name__ == "__main__":
    unittest.main()
