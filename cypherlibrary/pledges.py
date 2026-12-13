"""Preservation pledges: a shelf's standing commitment to a collection.

Replication health can say a work is down to its last known sources,
but nothing recorded a volunteer's decision to *be* one of those
sources for a whole collection — so a later policy change, an
``unpin``, or simple forgetting could quietly drop the very works
the operator meant to keep. A pledge is that decision as data:

- The target is a collection follow ID (``cl1ser-...@<curator-key>``,
  tracking the series' current version as the curator updates it) or
  one exact version ID (``cl1col-...``, that version only). The
  curator key is part of a follow ID for the same reason as in the
  pinning policy: a series string copied under another key must not
  redirect a pledge.
- While a pledge is active it binds this shelf: sync pins the
  collection's works even when the pinning policy or an earlier
  ``unpin`` would refuse them, and ``unpin`` refuses a pledged work
  until the pledge is removed or expires. An explicit commitment
  beats a standing filter; removing the pledge is the explicit act
  that ends it.
- A pledge may carry an expiry (``until``). Expired pledges stop
  binding but stay listed, so the operator sees the commitment lapse
  instead of wondering where it went; renewing is pledging again.

Honest limits: a pledge is local and unsigned. It is not gossiped,
not proof to anyone else, and not a guarantee — the disk budget,
the pending caps, the curator blocklist, and key revocation still
apply, and a forked series selects nothing until its curator
resolves it. What it does is make this shelf keep its own word and
say plainly (``pledge list``, ``health``) when it is not keeping it:
collection unknown, works missing, pledge expired.
"""

from __future__ import annotations

from dataclasses import dataclass

from .catalog import is_valid_collection_id, is_valid_series_id
from .work import is_hex

# Bounds for pledges read back from disk: the operator's own file,
# but a corrupt or hostile one must not make the node allocate or
# compare unboundedly. Oversized input is refused, not truncated —
# silently dropping a pledge would break a commitment quietly,
# which is the failure this module exists to prevent.
MAX_PLEDGES = 1_000
MAX_PLEDGE_NOTE = 200
# Pledge timestamps share the catalog's sanity ceiling (2100-01-01).
MAX_PLEDGE_TIME = 4_102_444_800
# A pledge is made when the operator makes it: one dated far in the
# future in a copied pledges.json is not a commitment this shelf's
# operator made, yet it would bind the shelf immediately (activity
# is judged by 'until' alone). Loaders refuse it past this clock
# skew, the same allowance key statements take.
MAX_PLEDGE_FUTURE_SKEW = 86_400


def is_valid_pledge_target(value: object) -> bool:
    """A follow ID (series@curator-key) or an exact version ID.

    A bare series ID is refused: it does not name whose list it is,
    and another key can copy the string."""
    if is_valid_collection_id(value):
        return True
    if not isinstance(value, str):
        return False
    series, separator, curator = value.partition("@")
    return bool(separator) and is_valid_series_id(series) and is_hex(curator, 64)


def _is_time(value: object) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 < value <= MAX_PLEDGE_TIME
    )


@dataclass(frozen=True)
class Pledge:
    """One shelf's commitment to keep a collection's works."""

    target: str
    pledged_at: int
    until: int | None = None
    note: str = ""

    def __post_init__(self) -> None:
        target = self.target.strip().lower() if isinstance(self.target, str) else ""
        if not is_valid_pledge_target(target):
            raise ValueError(
                "pledge target must be a collection follow ID "
                "(cl1ser-...@<curator-key>, from 'collection list') or "
                "an exact version ID (cl1col-...); a bare series ID "
                "does not name whose list it is"
            )
        object.__setattr__(self, "target", target)
        if not _is_time(self.pledged_at):
            raise ValueError("pledged_at must be a Unix timestamp")
        if self.until is not None:
            if not _is_time(self.until):
                raise ValueError("until must be a Unix timestamp")
            if self.until <= self.pledged_at:
                raise ValueError("a pledge cannot expire before it is made")
        if not isinstance(self.note, str) or len(self.note) > MAX_PLEDGE_NOTE:
            raise ValueError(
                f"pledge note must be text of at most {MAX_PLEDGE_NOTE} characters"
            )
        # The note reaches terminals; control characters would let a
        # copied note repaint the operator's screen.
        object.__setattr__(
            self, "note",
            "".join(c if c.isprintable() else "?" for c in self.note.strip()),
        )

    @property
    def is_follow(self) -> bool:
        return "@" in self.target

    def is_active(self, now: int) -> bool:
        return self.until is None or now < self.until

    def to_dict(self) -> dict:
        return {
            "target": self.target,
            "pledged_at": self.pledged_at,
            "until": self.until,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: object) -> "Pledge":
        """Parse a persisted pledge, refusing anything malformed.

        Unknown fields are refused too: a field this version does
        not understand might be a condition it would silently
        ignore, keeping (or dropping) works against the operator's
        actual commitment."""
        if not isinstance(data, dict):
            raise ValueError("pledge must be a JSON object")
        known = {"target", "pledged_at", "until", "note"}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown pledge fields: {sorted(unknown)}")
        return cls(
            target=data.get("target", ""),
            pledged_at=data.get("pledged_at", 0),
            until=data.get("until"),
            note=data.get("note", ""),
        )
