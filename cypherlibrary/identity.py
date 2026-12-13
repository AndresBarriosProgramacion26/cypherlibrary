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

The key file itself is handled as hostile until proven otherwise: a
shelf directory travels in backups and copied folders, so
``curator.key`` may be a symlink someone planted. Reading never
follows a link (a planted link could make the shelf sign with a key
the planter also holds), never reads a non-regular or oversized
file, and creating a key publishes it atomically at mode 0600 — the
secret is never briefly world-readable while a later ``chmod``
catches up, and a dangling planted link receives nothing.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import stat
import tempfile
from pathlib import Path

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


#: A key file holds 64 hex chars and a newline. Anything far larger
#: is not a key this shelf wrote and is refused unread.
MAX_KEY_FILE_BYTES = 4096


class KeyFileError(ValueError):
    """A key file is present but is not a usable key file: a symlink,
    a non-regular file, oversized, not UTF-8, or not 64 hex chars.
    A ``ValueError`` so existing callers that refuse a bad key keep
    refusing; the message never carries the file's contents."""


def load_identity_file(
    path: str | Path, *, tighten_permissions: bool = True
) -> Identity | None:
    """The identity stored at ``path``, or ``None`` when no file is
    there. A present-but-unusable file raises ``KeyFileError`` (or
    ``OSError`` when it cannot be opened at all); it is never
    silently treated as absent, because minting a fresh key over a
    damaged one would orphan the old pseudonym without a word.

    A symlink is refused, not followed, and the open itself carries
    ``O_NOFOLLOW`` where the platform has it, so swapping the file
    for a link between the check and the open gains nothing. On
    POSIX a group/world-readable key is tightened to 0600 as it is
    loaded (best effort) unless ``tighten_permissions`` is false —
    the doctor passes false, because diagnosing a shelf must not
    quietly change it before reporting what it found.
    """
    key_file = Path(path)
    try:
        info = key_file.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        raise KeyFileError(
            f"{key_file.name} is a symbolic link; refusing to follow "
            f"it to a key stored elsewhere")
    if not stat.S_ISREG(info.st_mode):
        raise KeyFileError(f"{key_file.name} is not a regular file")
    if info.st_size > MAX_KEY_FILE_BYTES:
        raise KeyFileError(
            f"{key_file.name} is {info.st_size} bytes, far larger "
            f"than a key; refusing to read it")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    handle = os.open(key_file, flags)
    try:
        opened = os.fstat(handle)
        if not stat.S_ISREG(opened.st_mode):
            raise KeyFileError(f"{key_file.name} is not a regular file")
        if opened.st_size > MAX_KEY_FILE_BYTES:
            raise KeyFileError(
                f"{key_file.name} grew past the key-file limit while "
                f"being read; refusing it")
        if (tighten_permissions and os.name == "posix"
                and opened.st_mode & 0o077):
            try:
                os.fchmod(handle, 0o600)
            except OSError:
                pass
        chunks = []
        remaining = MAX_KEY_FILE_BYTES + 1
        while remaining > 0:
            chunk = os.read(handle, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(handle)
    if len(raw) > MAX_KEY_FILE_BYTES:
        raise KeyFileError(
            f"{key_file.name} grew past the key-file limit while "
            f"being read; refusing it")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise KeyFileError(f"{key_file.name} is not UTF-8 text") from error
    try:
        return Identity.from_private_hex(text.strip())
    except ValueError as error:
        raise KeyFileError(
            f"{key_file.name} does not hold a usable private key "
            f"({error})") from error


def load_or_create_identity_file(
    path: str | Path,
) -> tuple[Identity, bool]:
    """``(identity, created)`` for the key at ``path``.

    An existing file is loaded under the same rules as
    :func:`load_identity_file` and never overwritten. A new key is
    written to an exclusively created 0600 temporary file in the
    same directory, fsynced, and published with ``os.link``, which
    fails rather than replacing anything already at the name — so
    two first runs racing mint one key between them and both use
    it, a planted symlink (dangling or not) is left exactly as
    found with nothing written through it, and the secret exists
    at its final name only complete and owner-only. Filesystems
    without hard links fall back to an exclusive create at the
    final name, still 0600 from the first byte.
    """
    key_file = Path(path)
    existing = load_identity_file(key_file)
    if existing is not None:
        return existing, False
    key_file.parent.mkdir(parents=True, exist_ok=True)
    identity = Identity.generate()
    payload = (identity.private_key_hex + "\n").encode("utf-8")
    handle, tmp = tempfile.mkstemp(
        dir=key_file.parent, prefix=f".{key_file.name}-", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(tmp, key_file)
        except FileExistsError:
            # Another first run (or a planted link) got there first.
            # Load what is actually there; never replace it.
            winner = load_identity_file(key_file)
            if winner is None:  # vanished again; report, do not loop
                raise KeyFileError(
                    f"{key_file.name} appeared and vanished while a "
                    f"key was being created; try again")
            return winner, False
        except OSError:
            # No hard links here: exclusive create at the final name.
            try:
                final = os.open(
                    key_file,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL
                    | getattr(os, "O_NOFOLLOW", 0),
                    0o600)
            except FileExistsError:
                winner = load_identity_file(key_file)
                if winner is None:
                    raise KeyFileError(
                        f"{key_file.name} appeared and vanished while "
                        f"a key was being created; try again")
                return winner, False
            try:
                os.write(final, payload)
                os.fsync(final)
            finally:
                os.close(final)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    if os.name == "posix":
        # Best effort: make the new name itself durable.
        try:
            directory = os.open(key_file.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            pass
    return identity, True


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
