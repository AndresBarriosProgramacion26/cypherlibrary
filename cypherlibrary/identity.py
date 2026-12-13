"""Pseudonymous curator identities.

Reading needs no identity at all. A key is only needed to *publish* a
catalog record or sign a collection, so readers can tell that two records
came from the same curator and decide whether that curator's judgement is
worth following.

An identity is an Ed25519 keypair generated locally and never sent
anywhere. The public key is the identity; the pseudonym derived from it
(``curator-<first 12 hex chars>``) is stable across sessions. Lose the
private key and the pseudonym is gone — there is no account to recover,
because there is no account.

Signing and verification use the native Ed25519 library when it is
installed — the normal ``pip install`` path, and the one to prefer: it
is fast and constant-time. When it is absent (the single-file
``cypherlibrary.pyz`` on a bare Python 3.10+ interpreter, where native
code cannot load from inside a zip archive), the standard-library-only
fallback in ``_ed25519.py`` does the same mathematics with the same
keys and signatures, slower and not constant-time. The seed — the
32 private bytes — is identical either way, so an identity created by
one path signs and verifies under the other.
"""

from __future__ import annotations

import hashlib
import secrets

from . import _ed25519

try:
    from nacl.exceptions import BadSignatureError
    from nacl.signing import SigningKey, VerifyKey
except Exception:  # absent or unusable native library: use the fallback
    BadSignatureError = None  # type: ignore[assignment,misc]
    SigningKey = None  # type: ignore[assignment,misc]
    VerifyKey = None  # type: ignore[assignment,misc]

#: True when the native Ed25519 library is doing the signing.
NATIVE_ED25519 = SigningKey is not None


class Identity:
    """A locally generated Ed25519 identity for publishing and curating."""

    def __init__(self, seed: bytes) -> None:
        if len(seed) != 32:
            raise ValueError("seed must be exactly 32 bytes")
        self._seed = bytes(seed)
        if NATIVE_ED25519:
            self._public_key = bytes(SigningKey(self._seed).verify_key)
        else:
            self._public_key = _ed25519.public_key(self._seed)

    @classmethod
    def generate(cls) -> "Identity":
        """Generate a fresh random identity. Nothing leaves this machine."""
        return cls(secrets.token_bytes(32))

    @classmethod
    def from_seed(cls, seed: bytes) -> "Identity":
        """Deterministic identity from a 32-byte seed (e.g. a saved backup)."""
        if len(seed) != 32:
            raise ValueError("seed must be exactly 32 bytes")
        return cls(seed)

    @classmethod
    def from_private_hex(cls, hex_key: str) -> "Identity":
        """Restore an identity from its hex-encoded private key."""
        raw = bytes.fromhex(hex_key)
        if len(raw) != 32:
            raise ValueError("private key must be 32 bytes (64 hex chars)")
        return cls(raw)

    @property
    def public_key(self) -> bytes:
        return self._public_key

    @property
    def public_key_hex(self) -> str:
        return self.public_key.hex()

    @property
    def private_key_hex(self) -> str:
        """Secret material. Anyone holding it can publish as you."""
        return self._seed.hex()

    @property
    def pseudonym(self) -> str:
        return pseudonym_for(self.public_key_hex)

    def sign(self, message: bytes) -> bytes:
        if NATIVE_ED25519:
            return SigningKey(self._seed).sign(message).signature
        return _ed25519.sign(self._seed, message)


def pseudonym_for(public_key_hex: str) -> str:
    """Stable human-readable pseudonym for a public key."""
    digest = hashlib.sha256(bytes.fromhex(public_key_hex)).hexdigest()
    return f"curator-{digest[:12]}"


def verify_signature(public_key_hex: str, message: bytes, signature: bytes) -> bool:
    """True if ``signature`` over ``message`` matches the public key."""
    try:
        public_key = bytes.fromhex(public_key_hex)
    except (ValueError, TypeError):
        return False
    if NATIVE_ED25519:
        try:
            VerifyKey(public_key).verify(message, signature)
            return True
        except (BadSignatureError, ValueError, TypeError):
            return False
    return _ed25519.verify(public_key, message, signature)
