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
"""

from __future__ import annotations

import hashlib

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey


class Identity:
    """A locally generated Ed25519 identity for publishing and curating."""

    def __init__(self, signing_key: SigningKey) -> None:
        self._signing_key = signing_key
        self._verify_key = signing_key.verify_key

    @classmethod
    def generate(cls) -> "Identity":
        """Generate a fresh random identity. Nothing leaves this machine."""
        return cls(SigningKey.generate())

    @classmethod
    def from_seed(cls, seed: bytes) -> "Identity":
        """Deterministic identity from a 32-byte seed (e.g. a saved backup)."""
        if len(seed) != 32:
            raise ValueError("seed must be exactly 32 bytes")
        return cls(SigningKey(seed))

    @classmethod
    def from_private_hex(cls, hex_key: str) -> "Identity":
        """Restore an identity from its hex-encoded private key."""
        raw = bytes.fromhex(hex_key)
        if len(raw) != 32:
            raise ValueError("private key must be 32 bytes (64 hex chars)")
        return cls(SigningKey(raw))

    @property
    def public_key(self) -> bytes:
        return bytes(self._verify_key)

    @property
    def public_key_hex(self) -> str:
        return self.public_key.hex()

    @property
    def private_key_hex(self) -> str:
        """Secret material. Anyone holding it can publish as you."""
        return bytes(self._signing_key).hex()

    @property
    def pseudonym(self) -> str:
        return pseudonym_for(self.public_key_hex)

    def sign(self, message: bytes) -> bytes:
        return self._signing_key.sign(message).signature


def pseudonym_for(public_key_hex: str) -> str:
    """Stable human-readable pseudonym for a public key."""
    digest = hashlib.sha256(bytes.fromhex(public_key_hex)).hexdigest()
    return f"curator-{digest[:12]}"


def verify_signature(public_key_hex: str, message: bytes, signature: bytes) -> bool:
    """True if ``signature`` over ``message`` matches the public key."""
    try:
        VerifyKey(bytes.fromhex(public_key_hex)).verify(message, signature)
        return True
    except (BadSignatureError, ValueError, TypeError):
        return False
