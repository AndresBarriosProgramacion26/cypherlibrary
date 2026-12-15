"""Rendezvous/signaling: punch introductions without out-of-band files.

Hole punching (``punchtransport.py``) carries shelf traffic between
two NATted machines, and a signed punch invite (``punchinvite.py``)
packages one side's reflexive address and token — but the invite
file itself still had to travel out of band, and both operators had
to already know how to reach each other to exchange it. A rendezvous
server removes that delivery step for shelves that opt in:

* the serving shelf posts a **signed presence**: its curator key,
  its reflexive ``host:port``, an encryption key (below), and a
  bounded validity window, signed by the curator key so the server
  cannot repoint the presence at another address or extend it;
* a reader who knows the shelf's curator key (from the catalog,
  a collection, a directory — the key is already public) looks the
  presence up, verifies the signature and window, and posts an
  **introduction**: its own ordinary signed punch invite (reader
  address + generated token), sealed to the presence's encryption
  key, so the server stores opaque ciphertext;
* the shelf fetches its introductions by proving it holds the
  curator key (a fresh signed fetch proof; nonces are single-use),
  unseals each one, verifies the invite inside exactly as a
  hand-delivered invite file, and writes it owner-only for
  ``punch-serve --reader-invite``. The reader presents the same
  invite with ``punch-sync --own-invite`` toward the address the
  presence named. Neither side hand-types an address or a token,
  and no file travels out of band.

The encryption key is an X25519 keypair derived from the curator
seed under a domain-separated hash and published inside the signed
presence, so a reader can seal to it knowing the curator key
vouched for it, and the shelf needs no second key file. Sealing
uses PyNaCl's ``SealedBox`` (the declared dependency); on the
bare-interpreter single-file build, where PyNaCl cannot load,
announce/introduce/fetch refuse with a named reason rather than
falling back to a plaintext introduction the server could read.

Trust, honestly: the rendezvous server is a carrier, not an
authority. It cannot forge a presence (signed), cannot read an
introduction (sealed), and cannot alter either without detection.
It *can* withhold, delay, or drop presences and introductions,
replay a presence inside its window (a stale reflexive address —
the punch then simply fails, and the window is bounded), and it
learns metadata: which curator keys announce, which shelf an
introduction targets, when, and from which addresses the posts
arrive. Posting a presence is therefore opt-in and public to
anyone who knows the curator key and asks the same server — the
presence names where the shelf can be punched toward during the
window, like announcing any shelf address. There is no listing
endpoint: a presence is fetched by exact key only, and
introductions are fetched only by the key they target. The server
keeps everything in memory, prunes on expiry, caps presences,
targets, introductions per target, body size, and request rate;
restarting it forgets every presence, and shelves re-announce.
Both operators must still run their punch side inside the window,
endpoint-dependent or carrier-grade NAT may still defeat the
punch, and a relay remains the fallback. Run the server over
HTTPS (``--tls-cert/--tls-key``) when the path to it should not
see the metadata either; the sealing protects the introduction
contents either way.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler

from .holepunch import PunchError, parse_peer_spec
from .httpserver import HANDLER_TIMEOUT_SECONDS, BoundedThreadingHTTPServer
from .identity import verify_signature
from .punchinvite import PunchInvite, PunchInviteError, parse_invite
from .ratelimit import CATALOG as RATE_CATALOG
from .ratelimit import RateLimiter
from .statefile import loads_bounded_json
from .trust import normalize_curator_key
from .work import is_hex

try:
    from nacl.exceptions import CryptoError
    from nacl.public import PrivateKey, PublicKey, SealedBox
except Exception:  # absent native library: sealing unavailable
    CryptoError = None  # type: ignore[assignment,misc]
    PrivateKey = None  # type: ignore[assignment,misc]
    PublicKey = None  # type: ignore[assignment,misc]
    SealedBox = None  # type: ignore[assignment,misc]

#: True when introductions can be sealed/unsealed on this install.
SEALING_AVAILABLE = SealedBox is not None

PRESENCE_FORMAT = "cypherlibrary-rendezvous-presence/1"
INTRODUCTION_FORMAT = "cypherlibrary-rendezvous-introduction/1"
INNER_FORMAT = "cypherlibrary-rendezvous-introduction-inner/1"
FETCH_FORMAT = "cypherlibrary-rendezvous-fetch/1"

# A presence is a punch window, not a standing address: at most a
# day, matching the punch invite it leads to.
MAX_PRESENCE_LIFETIME_SECONDS = 24 * 60 * 60
MAX_FUTURE_SKEW_SECONDS = 300
FETCH_PROOF_FRESH_SECONDS = 300

MAX_PRESENCES = 4096
MAX_TARGETS = 4096
MAX_INTRODUCTIONS_PER_TARGET = 32
MAX_FETCH_NONCES = 8192
# One presence / envelope / proof is a small JSON object; the sealed
# invite inside an envelope is itself capped (MAX_INVITE_BYTES).
MAX_BODY_BYTES = 32 * 1024
MAX_SEALED_HEX = 24 * 1024
MAX_CONCURRENT_REQUESTS = 64
CLIENT_TIMEOUT_SECONDS = 15
MAX_RESPONSE_BYTES = 1024 * 1024

_PRESENCE_FIELDS = frozenset({
    "format", "key", "address", "encryption_key",
    "issued_at", "expires_at", "signature",
})
_INTRODUCTION_FIELDS = frozenset({
    "format", "target", "issued_at", "expires_at", "sealed",
})
_FETCH_FIELDS = frozenset({
    "format", "key", "timestamp", "nonce", "signature",
})


class RendezvousError(ValueError):
    """A rendezvous operation was refused or failed.

    Messages never carry a token or sealed contents.
    """


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _checked_address(address: object) -> str:
    if not isinstance(address, str):
        raise RendezvousError("address must be a host:port string")
    try:
        host, port = parse_peer_spec(address)
    except PunchError as error:
        raise RendezvousError(
            f"address is not a plain host:port: {error}") from None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (ip.is_multicast or ip.is_unspecified
                           or str(ip) == "255.255.255.255"):
        raise RendezvousError(
            f"address {address} names no single peer to punch "
            "toward (multicast/unspecified/broadcast refused)")
    host_part = f"[{host}]" if ":" in host else host
    return f"{host_part}:{port}"


def _checked_window(issued_at: object, expires_at: object,
                    now: int, what: str) -> tuple[int, int]:
    for label, value in (("issued_at", issued_at),
                         ("expires_at", expires_at)):
        if (not isinstance(value, int) or isinstance(value, bool)
                or value < 0):
            raise RendezvousError(f"{what} {label} must be a timestamp")
    if expires_at <= issued_at:  # type: ignore[operator]
        raise RendezvousError(f"{what} expires before it was issued")
    if expires_at - issued_at > MAX_PRESENCE_LIFETIME_SECONDS:  # type: ignore[operator]
        raise RendezvousError(f"{what} lifetime exceeds 24 hours")
    if issued_at > now + MAX_FUTURE_SKEW_SECONDS:  # type: ignore[operator]
        raise RendezvousError(
            f"{what} is future-dated beyond clock skew; refusing it")
    if expires_at <= now:  # type: ignore[operator]
        raise RendezvousError(f"{what} has expired")
    return issued_at, expires_at  # type: ignore[return-value]


def _require_sealing() -> None:
    if not SEALING_AVAILABLE:
        raise RendezvousError(
            "rendezvous introductions are sealed with PyNaCl, which "
            "is not available on this install (the single-file build "
            "on a bare interpreter); refusing to post or fetch a "
            "plaintext introduction the server could read — use a "
            "normal install, or exchange a punch invite out of band")


def _encryption_private_key(identity):
    """The shelf's rendezvous X25519 key, derived from its seed.

    Domain-separated so the encryption key is never the signing
    key reused in another protocol; losing the curator key loses
    both, which is already total for that pseudonym.
    """
    _require_sealing()
    seed = bytes.fromhex(identity.private_key_hex)
    derived = hashlib.sha256(
        b"cypherlibrary-rendezvous-x25519\0" + seed).digest()
    return PrivateKey(derived)


def encryption_public_key_hex(identity) -> str:
    return bytes(_encryption_private_key(identity).public_key).hex()


@dataclass(frozen=True)
class Presence:
    """One signed rendezvous presence: who, where, until when."""

    key: str
    address: str
    encryption_key: str
    issued_at: int
    expires_at: int
    signature: str = ""

    def unsigned_payload(self) -> dict:
        return {"format": PRESENCE_FORMAT, "key": self.key,
                "address": self.address,
                "encryption_key": self.encryption_key,
                "issued_at": self.issued_at,
                "expires_at": self.expires_at}

    def verify(self) -> bool:
        return (is_hex(self.signature, 128)
                and verify_signature(
                    self.key, _canonical(self.unsigned_payload()),
                    bytes.fromhex(self.signature)))

    def to_dict(self) -> dict:
        return {**self.unsigned_payload(), "signature": self.signature}


def create_presence(identity, address: str, *, minutes: int = 60,
                    now: int | None = None) -> Presence:
    if (not isinstance(minutes, int) or isinstance(minutes, bool)
            or not 1 <= minutes <= MAX_PRESENCE_LIFETIME_SECONDS // 60):
        raise RendezvousError(
            "presence lifetime must be 1-"
            f"{MAX_PRESENCE_LIFETIME_SECONDS // 60} minutes")
    issued_at = int(time.time()) if now is None else now
    unsigned = Presence(
        key=identity.public_key_hex,
        address=_checked_address(address),
        encryption_key=encryption_public_key_hex(identity),
        issued_at=issued_at,
        expires_at=issued_at + minutes * 60,
    )
    return Presence(**{**unsigned.__dict__,
                       "signature": identity.sign(
                           _canonical(unsigned.unsigned_payload())).hex()})


def parse_presence(data: object, now: int | None = None) -> Presence:
    """Parse and verify a presence (dict). Hostile input throughout."""
    if not isinstance(data, dict) or set(data) != _PRESENCE_FIELDS:
        raise RendezvousError(
            "presence fields are not the rendezvous-presence/1 set")
    if data.get("format") != PRESENCE_FORMAT:
        raise RendezvousError("not a rendezvous-presence/1 record")
    try:
        key = normalize_curator_key(data.get("key"))
    except ValueError:
        raise RendezvousError("presence key is not a curator key") from None
    encryption_key = data.get("encryption_key")
    if not isinstance(encryption_key, str) \
            or not is_hex(encryption_key.lower(), 64):
        raise RendezvousError("presence encryption key is invalid")
    current = int(time.time()) if now is None else now
    issued_at, expires_at = _checked_window(
        data.get("issued_at"), data.get("expires_at"), current,
        "presence")
    signature = data.get("signature")
    if not isinstance(signature, str) or not is_hex(signature.lower(), 128):
        raise RendezvousError("presence signature is invalid")
    presence = Presence(
        key=key, address=_checked_address(data.get("address")),
        encryption_key=encryption_key.lower(),
        issued_at=issued_at, expires_at=expires_at,
        signature=signature.lower())
    if not presence.verify():
        raise RendezvousError(
            "presence signature does not verify; refusing it (it was "
            "altered after signing, or not signed by the key it names)")
    return presence


def seal_introduction(presence: Presence, invite: PunchInvite) -> dict:
    """The envelope a reader posts: the invite, sealed to the shelf."""
    _require_sealing()
    inner = {"format": INNER_FORMAT, "target": presence.key,
             "invite": invite.to_dict()}
    sealed = SealedBox(
        PublicKey(bytes.fromhex(presence.encryption_key))
    ).encrypt(_canonical(inner))
    return {"format": INTRODUCTION_FORMAT, "target": presence.key,
            "issued_at": invite.issued_at,
            "expires_at": invite.expires_at,
            "sealed": sealed.hex()}


def parse_introduction_envelope(data: object,
                                now: int | None = None) -> dict:
    """Validate an envelope's shape/window (contents stay sealed)."""
    if not isinstance(data, dict) or set(data) != _INTRODUCTION_FIELDS:
        raise RendezvousError(
            "introduction fields are not the "
            "rendezvous-introduction/1 set")
    if data.get("format") != INTRODUCTION_FORMAT:
        raise RendezvousError("not a rendezvous-introduction/1 record")
    try:
        target = normalize_curator_key(data.get("target"))
    except ValueError:
        raise RendezvousError(
            "introduction target is not a curator key") from None
    current = int(time.time()) if now is None else now
    issued_at, expires_at = _checked_window(
        data.get("issued_at"), data.get("expires_at"), current,
        "introduction")
    sealed = data.get("sealed")
    if (not isinstance(sealed, str) or not sealed
            or len(sealed) > MAX_SEALED_HEX
            or len(sealed) % 2
            or not is_hex(sealed.lower(), len(sealed))):
        raise RendezvousError("introduction sealed contents are invalid")
    return {"format": INTRODUCTION_FORMAT, "target": target,
            "issued_at": issued_at, "expires_at": expires_at,
            "sealed": sealed.lower()}


def open_introduction(identity, envelope: dict,
                      now: int | None = None) -> PunchInvite:
    """Unseal one envelope addressed to this shelf; verify the invite."""
    _require_sealing()
    checked = parse_introduction_envelope(envelope, now=now)
    if checked["target"] != identity.public_key_hex:
        raise RendezvousError(
            "introduction is addressed to another shelf; refusing it")
    try:
        plaintext = SealedBox(_encryption_private_key(identity)).decrypt(
            bytes.fromhex(checked["sealed"]))
    except CryptoError:
        raise RendezvousError(
            "introduction does not unseal for this shelf; refusing it"
        ) from None
    try:
        inner = loads_bounded_json(plaintext)
    except ValueError:
        raise RendezvousError(
            "introduction contents are not valid JSON") from None
    if (not isinstance(inner, dict)
            or set(inner) != {"format", "target", "invite"}
            or inner.get("format") != INNER_FORMAT
            or inner.get("target") != identity.public_key_hex):
        raise RendezvousError(
            "introduction contents are not addressed to this shelf")
    try:
        return parse_invite(inner.get("invite"), now=now)
    except PunchInviteError as error:
        raise RendezvousError(
            f"introduction invite is refused: {error}") from None


def create_fetch_proof(identity, *, now: int | None = None,
                       nonce: str | None = None) -> dict:
    unsigned = {"format": FETCH_FORMAT,
                "key": identity.public_key_hex,
                "timestamp": int(time.time()) if now is None else now,
                "nonce": nonce or secrets.token_hex(16)}
    return {**unsigned,
            "signature": identity.sign(_canonical(unsigned)).hex()}


def parse_fetch_proof(data: object, expected_key: str,
                      now: int | None = None) -> dict:
    if not isinstance(data, dict) or set(data) != _FETCH_FIELDS:
        raise RendezvousError(
            "fetch proof fields are not the rendezvous-fetch/1 set")
    if data.get("format") != FETCH_FORMAT:
        raise RendezvousError("not a rendezvous-fetch/1 proof")
    try:
        key = normalize_curator_key(data.get("key"))
    except ValueError:
        raise RendezvousError("fetch proof key is not a curator key") from None
    if key != expected_key:
        raise RendezvousError(
            "fetch proof is signed for another shelf's introductions")
    timestamp = data.get("timestamp")
    current = int(time.time()) if now is None else now
    if (not isinstance(timestamp, int) or isinstance(timestamp, bool)
            or abs(current - timestamp) > FETCH_PROOF_FRESH_SECONDS):
        raise RendezvousError(
            "fetch proof is stale or future-dated; sign a fresh one")
    nonce = data.get("nonce")
    if not isinstance(nonce, str) or not is_hex(nonce.lower(), 32):
        raise RendezvousError("fetch proof nonce is invalid")
    signature = data.get("signature")
    if not isinstance(signature, str) or not is_hex(signature.lower(), 128):
        raise RendezvousError("fetch proof signature is invalid")
    unsigned = {"format": FETCH_FORMAT, "key": key,
                "timestamp": timestamp, "nonce": nonce.lower()}
    if not verify_signature(key, _canonical(unsigned),
                            bytes.fromhex(signature)):
        raise RendezvousError(
            "fetch proof signature does not verify; refusing it")
    return {**unsigned, "signature": signature.lower()}


class RendezvousStore:
    """In-memory presences + sealed introductions, expiry-pruned.

    The store never sees an introduction's contents and keeps no
    listing: presences are read by exact key, introductions only by
    the targeted key proving itself with a fresh signed fetch proof.
    Fetching consumes the introductions — a shelf that fetched and
    then crashed asks the reader to introduce again, rather than
    bearer invites lingering on a third party's disk (there is no
    disk: a restart forgets everything).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._presences: dict[str, Presence] = {}
        self._introductions: dict[str, list[dict]] = {}
        self._nonces: dict[tuple[str, str], int] = {}

    def _prune(self, now: int) -> None:
        self._presences = {k: p for k, p in self._presences.items()
                           if p.expires_at > now}
        self._introductions = {
            k: [e for e in v if e["expires_at"] > now]
            for k, v in self._introductions.items()}
        self._introductions = {k: v for k, v in
                               self._introductions.items() if v}
        self._nonces = {k: exp for k, exp in self._nonces.items()
                        if exp > now}

    def post_presence(self, data: object,
                      now: int | None = None) -> Presence:
        current = int(time.time()) if now is None else now
        presence = parse_presence(data, now=current)
        with self._lock:
            self._prune(current)
            existing = self._presences.get(presence.key)
            if existing is not None:
                if presence.issued_at < existing.issued_at:
                    raise RendezvousError(
                        "a newer presence for this key is already "
                        "posted; refusing to roll it back")
                if presence.issued_at == existing.issued_at \
                        and presence != existing:
                    raise RendezvousError(
                        "a different presence for this key with the "
                        "same issue time is already posted; refusing "
                        "the conflicting one")
            elif len(self._presences) >= MAX_PRESENCES:
                raise RendezvousError(
                    "rendezvous presence table is full; try again "
                    "after some presences expire")
            self._presences[presence.key] = presence
        return presence

    def get_presence(self, key: str,
                     now: int | None = None) -> Presence | None:
        current = int(time.time()) if now is None else now
        with self._lock:
            self._prune(current)
            return self._presences.get(key)

    def post_introduction(self, target: str, data: object,
                          now: int | None = None) -> dict:
        current = int(time.time()) if now is None else now
        envelope = parse_introduction_envelope(data, now=current)
        if envelope["target"] != target:
            raise RendezvousError(
                "introduction target does not match the address it "
                "was posted to")
        with self._lock:
            self._prune(current)
            queue = self._introductions.get(target)
            if queue is None:
                if len(self._introductions) >= MAX_TARGETS:
                    raise RendezvousError(
                        "rendezvous introduction table is full; try "
                        "again after some introductions expire")
                queue = self._introductions[target] = []
            if len(queue) >= MAX_INTRODUCTIONS_PER_TARGET:
                raise RendezvousError(
                    "this shelf already has the maximum queued "
                    "introductions; try again after it fetches or "
                    "some expire")
            queue.append(envelope)
        return envelope

    def fetch_introductions(self, key: str, proof: object,
                            now: int | None = None) -> list[dict]:
        current = int(time.time()) if now is None else now
        checked = parse_fetch_proof(proof, key, now=current)
        with self._lock:
            self._prune(current)
            nonce_key = (key, checked["nonce"])
            if nonce_key in self._nonces:
                raise RendezvousError(
                    "fetch proof nonce was already used; sign a "
                    "fresh proof")
            if len(self._nonces) >= MAX_FETCH_NONCES:
                raise RendezvousError(
                    "rendezvous fetch-proof table is full; try "
                    "again shortly")
            self._nonces[nonce_key] = (
                current + FETCH_PROOF_FRESH_SECONDS)
            return self._introductions.pop(key, [])


def make_rendezvous_server(store: RendezvousStore,
                           host: str = "127.0.0.1", port: int = 0,
                           rate_limiter: RateLimiter | bool | None = None,
                           tls_context=None,
                           max_concurrent_requests: int =
                           MAX_CONCURRENT_REQUESTS):
    if isinstance(max_concurrent_requests, bool) \
            or not isinstance(max_concurrent_requests, int) \
            or max_concurrent_requests < 1:
        raise RendezvousError("max_concurrent_requests must be at least 1")
    limiter = RateLimiter() if rate_limiter is None else rate_limiter or None

    class Handler(BaseHTTPRequestHandler):
        timeout = HANDLER_TIMEOUT_SECONDS

        def log_message(self, *args):
            pass

        def _json(self, status, payload, retry_after=None):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if retry_after is not None:
                self.send_header("Retry-After",
                                 str(max(1, int(retry_after))))
            self.end_headers()
            self.wfile.write(body)

        def _limited(self) -> bool:
            if limiter is None:
                return False
            wait = limiter.check(self.client_address[0], RATE_CATALOG)
            if wait is None:
                return False
            self._json(429, {"error": "rate limited",
                             "retry_after_seconds": round(wait, 3)},
                       retry_after=wait)
            return True

        def _read_json(self):
            length = self.headers.get("Content-Length")
            try:
                length = int(length)
            except (TypeError, ValueError):
                raise RendezvousError("missing Content-Length") from None
            if length < 0 or length > MAX_BODY_BYTES:
                raise RendezvousError("body over the size cap")
            raw = self.rfile.read(length)
            try:
                payload = loads_bounded_json(raw)
            except ValueError:
                raise RendezvousError("body is not JSON") from None
            if not isinstance(payload, dict):
                raise RendezvousError("body is not an object")
            return payload

        def do_GET(self):
            try:
                if self._limited():
                    return
                if self.path == "/info":
                    self._json(200, {
                        "format": "cypherlibrary-rendezvous/1",
                        "sealed_introductions": True})
                elif self.path.startswith("/presence/"):
                    key = self.path.removeprefix("/presence/")
                    try:
                        key = normalize_curator_key(key)
                    except ValueError:
                        self._json(400, {"error": "not a curator key"})
                        return
                    presence = store.get_presence(key)
                    if presence is None:
                        self._json(404, {"error": "no live presence "
                                                  "for that key"})
                    else:
                        self._json(200, presence.to_dict())
                else:
                    self._json(404, {"error": "not found"})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            try:
                if self._limited():
                    return
                if self.path == "/presence":
                    presence = store.post_presence(self._read_json())
                    self._json(200, {"posted": True,
                                     "expires_at": presence.expires_at})
                elif self.path.startswith("/introduce/"):
                    target = self.path.removeprefix("/introduce/")
                    try:
                        target = normalize_curator_key(target)
                    except ValueError:
                        self._json(400, {"error": "not a curator key"})
                        return
                    store.post_introduction(target, self._read_json())
                    self._json(200, {"posted": True})
                elif self.path.startswith("/introductions/"):
                    key = self.path.removeprefix("/introductions/")
                    try:
                        key = normalize_curator_key(key)
                    except ValueError:
                        self._json(400, {"error": "not a curator key"})
                        return
                    envelopes = store.fetch_introductions(
                        key, self._read_json())
                    self._json(200, {"introductions": envelopes})
                else:
                    self._json(404, {"error": "not found"})
            except RendezvousError as error:
                self._json(400, {"error": str(error)})
            except (BrokenPipeError, ConnectionResetError):
                pass

    return BoundedThreadingHTTPServer(
        (host, port), Handler,
        max_connections=max_concurrent_requests,
        tls_context=tls_context,
        busy_error="rendezvous busy",
    )


# -- client ----------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _checked_server_url(url: str) -> str:
    if not isinstance(url, str):
        raise RendezvousError("rendezvous server URL must be a string")
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise RendezvousError(
            "rendezvous server URL must be http(s)://host[:port]")
    if parsed.username or parsed.password or parsed.query \
            or parsed.fragment:
        raise RendezvousError(
            "rendezvous server URL must not carry credentials, a "
            "query, or a fragment")
    return url.strip().rstrip("/")


def _request(server_url: str, method: str, path: str,
             payload: dict | None = None) -> dict:
    base = _checked_server_url(server_url)
    data = None if payload is None else _canonical(payload)
    request = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    # ProxyHandler({}): environment proxy variables must not reroute
    # a rendezvous post; redirects are refused, so a server cannot
    # bounce a signed presence or sealed introduction elsewhere.
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=CLIENT_TIMEOUT_SECONDS) as reply:
            raw = reply.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raw = error.read(MAX_RESPONSE_BYTES + 1)
        detail = ""
        try:
            parsed = loads_bounded_json(raw)
            if isinstance(parsed, dict) and isinstance(
                    parsed.get("error"), str):
                detail = f": {parsed['error'][:200]}"
        except ValueError:
            pass
        raise RendezvousError(
            f"rendezvous server answered {error.code}{detail}") from None
    except (urllib.error.URLError, OSError) as error:
        raise RendezvousError(
            f"cannot reach rendezvous server: {error}") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RendezvousError("rendezvous server answer over the cap")
    try:
        parsed = loads_bounded_json(raw)
    except ValueError:
        raise RendezvousError(
            "rendezvous server answer is not JSON") from None
    if not isinstance(parsed, dict):
        raise RendezvousError("rendezvous server answer is not an object")
    return parsed


def post_presence(server_url: str, presence: Presence) -> dict:
    return _request(server_url, "POST", "/presence", presence.to_dict())


def lookup_presence(server_url: str, key: str,
                    now: int | None = None) -> Presence:
    """The verified live presence for ``key``, or refusal.

    The answer is hostile input: signature, window, and that it
    names the key asked for are all checked before anything in it
    (address, encryption key) is used.
    """
    try:
        key = normalize_curator_key(key)
    except ValueError:
        raise RendezvousError(
            "shelf key must be the full 64-hex curator key") from None
    presence = parse_presence(
        _request(server_url, "GET", f"/presence/{key}"), now=now)
    if presence.key != key:
        raise RendezvousError(
            "rendezvous server answered with a presence for another "
            "key; refusing it")
    return presence


def post_introduction(server_url: str, envelope: dict) -> dict:
    checked = parse_introduction_envelope(envelope)
    return _request(server_url, "POST",
                    f"/introduce/{checked['target']}", checked)


def fetch_introductions(server_url: str, identity,
                        now: int | None = None) -> list[PunchInvite]:
    """Fetch (consuming) and unseal this shelf's introductions.

    Envelopes that do not unseal or whose invite is refused are
    skipped; use :func:`fetch_introductions_report` to also get
    how many were refused.
    """
    invites, _refused = fetch_introductions_report(
        server_url, identity, now=now)
    return invites


def fetch_introductions_report(server_url: str, identity,
                               now: int | None = None
                               ) -> tuple[list[PunchInvite], int]:
    _require_sealing()
    proof = create_fetch_proof(identity, now=now)
    answer = _request(server_url, "POST",
                      f"/introductions/{identity.public_key_hex}", proof)
    envelopes = answer.get("introductions")
    if not isinstance(envelopes, list) \
            or len(envelopes) > MAX_INTRODUCTIONS_PER_TARGET:
        raise RendezvousError(
            "rendezvous server answer carries no usable "
            "introductions list")
    invites: list[PunchInvite] = []
    refused = 0
    for envelope in envelopes:
        try:
            invites.append(open_introduction(identity, envelope, now=now))
        except RendezvousError:
            refused += 1
    return invites, refused
