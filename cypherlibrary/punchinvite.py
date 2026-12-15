"""Signed, expiring punch invites: rendezvous without hand-copying.

``punch-serve``/``punch-sync`` (``punchtransport.py``) carry shelf
traffic over a punched UDP path, but starting one meant both
operators present at the same time, each hand-typing the other's
reflexive address and a token they had agreed out of band — three
values copied by hand, any typo a silent timeout. A punch invite
packages the serving side's half of that rendezvous into one file:
the inviter's reflexive ``host:port``, a freshly generated random
token, and a bounded validity window, signed by the shelf's curator
key so the file cannot be quietly repointed at another address or
given a longer life.

The flow: the serving operator learns their reflexive address
(``reflexive-address``), runs ``punch-invite <host:port> <file>``,
and hands the file to the reader however they already talk. The
reader then needs only ``punch-sync --invite <file>`` (plus their
own ``--local-port``): the address and token come from the invite.
Before that, ``punch-invite-check <file> [--expect-inviter KEY]``
inspects the invite without dialing, resolving, or opening a
shelf, so the reader can verify who signed it first — anyone can
sign an invite with their own key, and the signature alone does
not say the inviter is the operator the reader meant. The same
``--expect-inviter KEY`` on ``punch-sync --invite <file>``
enforces that expectation at dial time — a mismatch is refused
before any datagram — so the inspection is not a forgettable
step between a bearer invite and the first datagram.
The mirror flow removes the serving side's hand-copying too:
the reader issues an invite with the same command naming the
*reader's* reflexive address and hands it to the serving
operator, who runs ``punch-serve --reader-invite <file>
[--expect-inviter KEY]`` — peer address and token come from
that file, no positional peer is named, and the same
expectation semantics apply (malformed expectation or the
flag without ``--reader-invite`` is a usage error before the
file is read; a mismatch is refused before any socket or
datagram). With the serving shelf's own ``--invite`` (token
only, peer still named by hand) or a hand-typed peer there is
no reader inviter, so ``--expect-inviter`` is refused there.
The reader then presents the token from that same file with
``punch-sync --own-invite <file> <server-address>`` — token
only, because the reader's invite names the reader's address,
not the serving shelf's, so the server address is still
named by hand; ``--invite``/``--token``/``--expect-inviter``
beside ``--own-invite`` (the invite is the reader's own, so
there is no inviter to expect) and a missing server address
are usage errors before the file is read.
Either direction, the invite is the same signed format naming
the inviter's address; which side issued it decides who runs
``punch-sync --invite``, who runs
``punch-serve --reader-invite``, and who presents the token
with ``punch-sync --own-invite``.
The counterpart flow removes the last hand-typed address:
whoever received an invite answers it with
``punch-invite <own-reflexive-address> <file> --reply-to
<received-file> [--expect-inviter KEY]``, minting a second
invite signed by their own curator key, naming their own
address, and reusing the received invite's token — so the
serving side runs ``punch-serve --reader-invite
<counterpart>`` and the reader ``punch-sync --invite
<original>`` (or the mirror), and neither side hand-types an
address or a token. The received invite is verified first
(signature, window, hostile/oversized refused, nothing
written), ``--expect-inviter`` is only meaningful beside
``--reply-to``, and the counterpart never outlives the invite
it answers: by default it expires exactly when that invite
does, and a ``--minutes`` reaching past the remaining window
is refused rather than capped, so the operator is never
silently given a different window than they asked for.
Holding the received invite already means holding its bearer
token, so minting a counterpart grants no new power — but
the counterpart is another bearer copy of that token until
expiry, delivered out of band like the original.

Posture, matching the rest of the traversal code:

- **The invite is a bearer secret until it expires.** Whoever holds
  the file holds the token, and the token is what filters who may
  ask the serving shelf over the punched path. It is written
  owner-only (mode 0600), never printed by any command, and the
  creating command warns to treat the file like a password. The
  signature proves who issued it and that it was not altered; it
  does not encrypt anything, and the token is not encryption
  either — catalog and chunks remain readable on the UDP path.
- **Bounded life.** At most 24 hours from issue, refused once
  expired, and refused when future-dated beyond a small clock
  skew. An invite is for a rendezvous both operators still attend
  inside the window, not a standing address: nothing here is a
  signaling or rendezvous server (that is ``rendezvous.py``,
  which delivers this same invite sealed), and
  the NAT mapping itself still dies with the serving window.
- **Hostile-input parsing.** Reading an invite dials nothing — only
  an explicit ``punch-sync``/``punch-serve`` does. The file is
  size-capped before parsing, the field set and types are exact,
  the address passes the same peer-spec refusals as ``punch-probe``
  (multicast/unspecified/broadcast literal addresses refused; a
  hostname is resolved only when the punch itself runs, which
  refuses those again), the note is bounded and control-free, and
  the inviter signature must verify or the whole file is refused.
  Every refusal happens before any datagram is sent.

Honest limits: an invite removes hand-copying, not physics.
Endpoint-dependent (symmetric) or carrier-grade NAT may still
defeat the punch, the reflexive address in the invite may be stale
by the time it is used, both operators must still run their side
at roughly the same time inside the window, and a relay remains
the fallback. Anyone the file leaks to can use it until expiry —
there is no revocation short of not serving, or serving with a
different token.
"""

from __future__ import annotations

import ipaddress
import json
import os
import secrets
import stat
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .holepunch import PunchError, parse_peer_spec, validate_token
from .identity import verify_signature
from .statefile import loads_bounded_json
from .trust import normalize_curator_key
from .work import is_hex

INVITE_FORMAT = "cypherlibrary-punch-invite/1"
# One small JSON object; anything larger was not written here and
# is refused before parsing, like the other signed files.
MAX_INVITE_BYTES = 16 * 1024
MAX_INVITE_NOTE = 200
# A rendezvous window, not a standing credential: a day at most.
MAX_INVITE_LIFETIME_SECONDS = 24 * 60 * 60
# Clocks on two home machines disagree by a little; an invite
# issued slightly "in the future" is skew, not forgery. Beyond
# this, refuse rather than guess.
MAX_INVITE_FUTURE_SKEW_SECONDS = 300
# 24 random bytes as URL-safe text: 32 characters from the token
# alphabet validate_token accepts, far past guessing.
_TOKEN_BYTES = 24

_FIELDS = frozenset({
    "format", "inviter", "role", "address", "issued_at",
    "expires_at", "token", "note", "signature",
})


class PunchInviteError(ValueError):
    """A punch invite is malformed, unverifiable, or out of window.

    Messages never carry the token: an invite error is printed to
    the operator's terminal and may be pasted into a bug report.
    """


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _checked_address(address: object) -> str:
    """The canonical ``host:port`` an invite may name, or refusal.

    Same spec refusals as an operator-typed punch peer, plus the
    literal-address refusals ``resolve_peer`` applies after
    resolution — applied here without resolving, because reading
    an invite must not touch the network. A hostname passes on
    shape alone and is refused at punch time if it resolves to a
    multicast/unspecified/broadcast address.
    """
    if not isinstance(address, str):
        raise PunchInviteError("invite address must be a host:port string")
    try:
        host, port = parse_peer_spec(address)
    except PunchError as error:
        raise PunchInviteError(
            f"invite address is not a plain host:port: {error}"
        ) from None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (ip.is_multicast or ip.is_unspecified
                           or str(ip) == "255.255.255.255"):
        raise PunchInviteError(
            f"invite address {address} names no single peer to punch "
            "toward (multicast/unspecified/broadcast refused)")
    host_part = f"[{host}]" if ":" in host else host
    return f"{host_part}:{port}"


def _checked_note(note: object) -> str:
    if not isinstance(note, str) or len(note) > MAX_INVITE_NOTE:
        raise PunchInviteError(
            f"invite note must be at most {MAX_INVITE_NOTE} characters")
    if any(not char.isprintable() for char in note):
        raise PunchInviteError(
            "invite note carries control characters; refusing it")
    return note


def _checked_token(token: object) -> str:
    try:
        checked = validate_token(token)  # type: ignore[arg-type]
    except PunchError:
        raise PunchInviteError(
            "invite token is not a valid punch token") from None
    if checked is None:
        raise PunchInviteError("invite carries no token")
    return checked


@dataclass(frozen=True)
class PunchInvite:
    """One signed rendezvous: who invites, where, until when."""

    inviter: str  # curator public key, 64 hex
    address: str  # inviter reflexive host:port, canonical
    issued_at: int
    expires_at: int
    token: str  # secret; never print this
    note: str = ""
    signature: str = ""

    def unsigned_payload(self) -> dict:
        return {"format": INVITE_FORMAT, "inviter": self.inviter,
                "role": "serve", "address": self.address,
                "issued_at": self.issued_at,
                "expires_at": self.expires_at, "token": self.token,
                "note": self.note}

    def verify(self) -> bool:
        return (is_hex(self.signature, 128)
                and verify_signature(
                    self.inviter,
                    _canonical(self.unsigned_payload()),
                    bytes.fromhex(self.signature)))

    def to_dict(self) -> dict:
        return {**self.unsigned_payload(), "signature": self.signature}

    def serialize(self) -> bytes:
        return (json.dumps(self.to_dict(), indent=1,
                           ensure_ascii=False) + "\n").encode("utf-8")


def create_invite(identity, address: str, *, minutes: int = 60,
                  note: str = "", now: int | None = None,
                  token: str | None = None) -> PunchInvite:
    """Sign a fresh invite naming this shelf's reflexive address.

    ``token`` exists for tests; operators never choose one — a
    generated token cannot be a reused password or a guessable
    word, and nobody has to type it.
    """
    if (not isinstance(minutes, int) or isinstance(minutes, bool)
            or not 1 <= minutes <= MAX_INVITE_LIFETIME_SECONDS // 60):
        raise PunchInviteError(
            "invite lifetime must be 1-"
            f"{MAX_INVITE_LIFETIME_SECONDS // 60} minutes")
    issued_at = int(time.time()) if now is None else now
    unsigned = PunchInvite(
        inviter=identity.public_key_hex,
        address=_checked_address(address),
        issued_at=issued_at,
        expires_at=issued_at + minutes * 60,
        token=_checked_token(
            secrets.token_urlsafe(_TOKEN_BYTES)
            if token is None else token),
        note=_checked_note(note),
    )
    return _signed(identity, unsigned)


def _signed(identity, unsigned: PunchInvite) -> PunchInvite:
    return PunchInvite(
        **{**unsigned.__dict__,
           "signature": identity.sign(
               _canonical(unsigned.unsigned_payload())).hex()})


def counterpart_expiry(reply_to: PunchInvite,
                       minutes: int | None = None,
                       now: int | None = None) -> int:
    """When a counterpart to ``reply_to`` may expire, or refusal.

    A counterpart answers a rendezvous someone else opened, so
    it must not extend that rendezvous: with no ``minutes`` it
    expires exactly when the received invite does, and a
    ``minutes`` reaching past the remaining window is refused
    outright — never silently capped to a window the operator
    did not ask for. An already-expired received invite
    answers nothing.
    """
    current = int(time.time()) if now is None else now
    if reply_to.expires_at <= current:
        raise PunchInviteError(
            "the invite being answered has expired; ask the "
            "inviter for a fresh one instead of replying to it")
    if minutes is None:
        # Exactly the received expiry, unless this clock runs
        # behind the inviter's (within the accepted skew) and
        # that would stretch the counterpart past the 24-hour
        # lifetime every invite is refused beyond.
        return min(reply_to.expires_at,
                   current + MAX_INVITE_LIFETIME_SECONDS)
    if (not isinstance(minutes, int) or isinstance(minutes, bool)
            or not 1 <= minutes <= MAX_INVITE_LIFETIME_SECONDS // 60):
        raise PunchInviteError(
            "invite lifetime must be 1-"
            f"{MAX_INVITE_LIFETIME_SECONDS // 60} minutes")
    expires_at = current + minutes * 60
    if expires_at > reply_to.expires_at:
        raise PunchInviteError(
            "a counterpart invite must not outlive the invite "
            "it answers: --minutes reaches past that invite's "
            "remaining window; ask for a fresh invite with a "
            "longer window, or use fewer minutes")
    return expires_at


def create_reply_invite(identity, address: str,
                        reply_to: PunchInvite, *,
                        minutes: int | None = None,
                        note: str = "",
                        now: int | None = None) -> PunchInvite:
    """Sign a counterpart invite answering a received one.

    ``reply_to`` must already be verified (``parse_invite``);
    the counterpart names this side's reflexive ``address``,
    is signed by this side's curator key, and reuses the
    received invite's token, so both files open the same
    rendezvous and neither side hand-types an address. It
    expires no later than the received invite (see
    ``counterpart_expiry``). The note is this side's own —
    the received note is not copied, so words are never
    re-signed under a key that did not write them.
    """
    issued_at = int(time.time()) if now is None else now
    unsigned = PunchInvite(
        inviter=identity.public_key_hex,
        address=_checked_address(address),
        issued_at=issued_at,
        expires_at=counterpart_expiry(reply_to, minutes, issued_at),
        token=_checked_token(reply_to.token),
        note=_checked_note(note),
    )
    return _signed(identity, unsigned)


def parse_invite(data: object, now: int | None = None) -> PunchInvite:
    """Parse and verify a punch invite (bytes, str, or dict).

    Hostile input: size capped before parsing, exact field set,
    every field type- and bound-checked before the signature, the
    window checked against ``now``, and the inviter signature must
    verify or the whole file is refused. Parsing dials nothing.
    """
    if isinstance(data, (bytes, bytearray)):
        if len(data) > MAX_INVITE_BYTES:
            raise PunchInviteError("invite file is too large")
        try:
            data = bytes(data).decode("utf-8")
        except UnicodeDecodeError:
            raise PunchInviteError(
                "invite file is not UTF-8") from None
    if isinstance(data, str):
        if len(data.encode("utf-8")) > MAX_INVITE_BYTES:
            raise PunchInviteError("invite file is too large")
        try:
            data = loads_bounded_json(data)
        except ValueError:
            raise PunchInviteError(
                "invite file is not valid JSON") from None
    if not isinstance(data, dict):
        raise PunchInviteError("invite must be a JSON object")
    fields = set(data)
    if fields != _FIELDS:
        unknown = sorted(fields - _FIELDS)
        missing = sorted(_FIELDS - fields)
        detail = []
        if unknown:
            detail.append(f"unknown fields: {unknown}")
        if missing:
            detail.append(f"missing fields: {missing}")
        raise PunchInviteError(
            "invite fields are not the punch-invite/1 set ("
            + "; ".join(detail) + ")")
    if data.get("format") != INVITE_FORMAT:
        raise PunchInviteError("not a cypherlibrary-punch-invite/1 file")
    if data.get("role") != "serve":
        raise PunchInviteError(
            "invite role is not 'serve'; refusing it")
    try:
        inviter = normalize_curator_key(data.get("inviter"))
    except ValueError:
        raise PunchInviteError(
            "invite inviter is not a curator key") from None
    address = _checked_address(data.get("address"))
    issued_at = data.get("issued_at")
    expires_at = data.get("expires_at")
    for label, value in (("issued_at", issued_at),
                         ("expires_at", expires_at)):
        if (not isinstance(value, int) or isinstance(value, bool)
                or value < 0):
            raise PunchInviteError(
                f"invite {label} must be a timestamp")
    if expires_at <= issued_at:
        raise PunchInviteError(
            "invite expires before it was issued; refusing it")
    if expires_at - issued_at > MAX_INVITE_LIFETIME_SECONDS:
        raise PunchInviteError(
            "invite lifetime exceeds 24 hours; refusing it")
    current = int(time.time()) if now is None else now
    if issued_at > current + MAX_INVITE_FUTURE_SKEW_SECONDS:
        raise PunchInviteError(
            "invite is future-dated beyond clock skew; refusing it")
    if expires_at <= current:
        raise PunchInviteError(
            "invite has expired; ask the inviter for a fresh one")
    token = _checked_token(data.get("token"))
    note = _checked_note(data.get("note"))
    signature = data.get("signature")
    if not isinstance(signature, str) \
            or not is_hex(signature.lower(), 128):
        raise PunchInviteError("invite signature is invalid")
    invite = PunchInvite(inviter=inviter, address=address,
                         issued_at=issued_at, expires_at=expires_at,
                         token=token, note=note,
                         signature=signature.lower())
    if not invite.verify():
        raise PunchInviteError(
            "invite signature does not verify; refusing the whole "
            "file (it was altered after signing, or not signed by "
            "the inviter it names)")
    return invite


def write_invite_file(path: str | Path, invite: PunchInvite,
                      *, overwrite: bool = False) -> None:
    """Write an invite owner-only; refuse to clobber by default.

    The file holds a secret, so it is created exclusively at mode
    0600 — never briefly group/world-readable, never through a
    planted symlink. ``overwrite`` replaces a plain regular file
    via an exclusively created 0600 temporary in the same
    directory; a symlink or non-regular file at the name is
    refused either way. Raises ``OSError`` with a named reason.
    """
    destination = Path(path)
    payload = invite.serialize()
    if not overwrite:
        flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | getattr(os, "O_NOFOLLOW", 0)
                 | getattr(os, "O_NONBLOCK", 0))
        try:
            descriptor = os.open(destination, flags, 0o600)
        except FileExistsError:
            raise OSError(
                f"{destination} already exists; refusing to "
                "overwrite an invite — choose a new file name, or "
                "pass --force to replace it") from None
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise OSError(
                    f"{destination} is not a regular file; "
                    "refusing to write an invite to it")
            if os.name == "posix":
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        return
    try:
        info = destination.lstat()
    except FileNotFoundError:
        info = None
    if info is not None and not stat.S_ISREG(info.st_mode):
        raise OSError(
            f"{destination} is not a regular file; refusing to "
            "replace it with an invite")
    parent = destination.parent if str(destination.parent) else Path(".")
    handle, tmp = tempfile.mkstemp(
        dir=parent, prefix=f".{destination.name}-", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, destination)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
