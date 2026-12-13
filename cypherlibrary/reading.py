"""Reading progress and bookmarks: the reader's own local state.

A shelf a person actually reads from remembers where they stopped.
This state is *personal and local only*: it is never signed, never
synced, never gossiped, and never leaves the machine — what someone
reads, and how far they got, is nobody else's business. It lives in
``reading.json`` beside the node's other state (in memory when the
node is), keyed by work ID, so it survives restarts and follows the
work across editions' records only in the sense that each edition is
its own work with its own progress.

Entries are deliberately small and bounded: a status
(``want`` / ``reading`` / ``finished``), a percentage, and a short
bookmark note ("chapter 12", "page 340"). The note is the reader's
own text, but it is still escaped when rendered — local state is not
a reason to trust markup. A corrupt file or entry never crashes the
reader and never touches the catalog: bad entries are skipped, and
the worst case is losing bookmarks, not books.

The file can still arrive from elsewhere — a restored backup, a
copied shelf — so loading treats it as hostile input: the file is
size-capped before parsing, deeply nested JSON is refused rather
than crashing the reader, entries must carry exactly the fields
this module writes with a status and percentage that agree (the
same consistency ``set`` enforces), a timestamp far in the future
is refused so one planted entry cannot pin itself to the top of
"Continue reading" forever, and of duplicate entries for one work
the newest wins. Saving writes through an exclusively created
temporary file (mode 0600 — what someone reads is private) and
renames it over ``reading.json``, so a planted symlink at a
predictable temporary name is never followed and the saved file
is never a symlink to somewhere else; if saving fails, the
in-memory state rolls back to match what is still on disk.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .statefile import loads_bounded_json
from .work import is_valid_work_id

STATUSES = ("want", "reading", "finished")
MAX_NOTE_LENGTH = 500
MAX_ENTRIES = 10_000
# A full file of maximum-length notes is well under this; anything
# larger was not written by this module and is refused unread.
MAX_FILE_BYTES = 32 * 1024 * 1024
# Entries scanned on load: more than MAX_ENTRIES so a file padded
# with junk entries cannot crowd the real bookmarks out of the
# scan, still bounded so parsing work stays finite.
MAX_SCANNED_ENTRIES = 100_000
# How far ahead of this machine's clock an entry may claim to be
# from (clock skew between machines sharing a shelf), mirroring
# the key-statement allowance.
MAX_FUTURE_SKEW_SECONDS = 24 * 60 * 60
FILENAME = "reading.json"
_FIELDS = frozenset({"work_id", "status", "percent", "note", "updated"})


@dataclass
class ReadingEntry:
    work_id: str
    status: str = "reading"
    percent: int = 0
    note: str = ""
    updated: int = 0

    def to_dict(self) -> dict:
        return {
            "work_id": self.work_id,
            "status": self.status,
            "percent": self.percent,
            "note": self.note,
            "updated": self.updated,
        }

    @classmethod
    def from_dict(cls, data: object) -> "ReadingEntry | None":
        """Parse one persisted entry, or None if it is not sane."""
        if not isinstance(data, dict) or not set(data) <= _FIELDS:
            return None
        work_id = data.get("work_id")
        status = data.get("status")
        percent = data.get("percent")
        note = data.get("note", "")
        updated = data.get("updated", 0)
        if not is_valid_work_id(work_id) or status not in STATUSES:
            return None
        if not isinstance(percent, int) or isinstance(percent, bool) \
                or not 0 <= percent <= 100:
            return None
        if not isinstance(note, str) or len(note) > MAX_NOTE_LENGTH:
            return None
        if not isinstance(updated, int) or isinstance(updated, bool) \
                or updated < 0 \
                or updated > time.time() + MAX_FUTURE_SKEW_SECONDS:
            return None
        # The consistency set() enforces, checked on the way in too:
        # finished means 100%, 100% means finished, and any progress
        # on a want-to-read work means it is being read. A file
        # claiming otherwise was not written by set().
        if (status == "finished") != (percent == 100):
            return None
        if status == "want" and percent > 0:
            return None
        return cls(work_id, status, percent, _clean_note(note), updated)


def _clean_note(note: str) -> str:
    cleaned = "".join(ch if ch.isprintable() else " " for ch in note)
    return " ".join(cleaned.split())[:MAX_NOTE_LENGTH].strip()


class ReadingState:
    """Progress/bookmarks for one shelf, persisted when it has a home."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        self.entries: dict[str, ReadingEntry] = {}
        if self.path:
            self._load()

    def _file(self) -> Path:
        assert self.path is not None
        return self.path / FILENAME

    def _load(self) -> None:
        try:
            if self._file().stat().st_size > MAX_FILE_BYTES:
                return  # oversized: not ours, refused unread
            with self._file().open("rb") as handle:
                raw = handle.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                return  # grew past the cap between stat and read
            data = loads_bounded_json(raw)
        except (OSError, ValueError):
            # Absent, corrupt, or nested past the depth cap:
            # start empty, books unaffected.
            return
        if not isinstance(data, list):
            return
        for item in data[:MAX_SCANNED_ENTRIES]:
            entry = ReadingEntry.from_dict(item)
            if entry is None:
                continue
            held = self.entries.get(entry.work_id)
            if held is not None:
                # Duplicates: the newest wins, an older copy later
                # in the file never rolls progress back.
                if entry.updated > held.updated:
                    self.entries[entry.work_id] = entry
            elif len(self.entries) < MAX_ENTRIES:
                self.entries[entry.work_id] = entry

    def _save(self) -> None:
        if not self.path:
            return
        self.path.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            [e.to_dict() for e in self.entries.values()],
            ensure_ascii=False, indent=1,
        )
        # Write-then-replace so a crash mid-save cannot truncate the
        # only copy of the reader's place in every book. The
        # temporary file is created exclusively (mkstemp, mode 0600)
        # under an unpredictable name: a symlink planted at a fixed
        # temporary name must not redirect the write onto another
        # file, and what someone reads stays private.
        handle, tmp = tempfile.mkstemp(
            dir=self.path, prefix=".reading-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, self._file())
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def get(self, work_id: str) -> ReadingEntry | None:
        return self.entries.get(work_id)

    def set(self, work_id: str, status: str, percent: int,
            note: str = "") -> ReadingEntry:
        """Record progress. Raises ValueError on anything out of bounds.

        Status and percent are kept consistent: finishing means 100%,
        reaching 100% means finished, and any progress on a
        want-to-read work means it is being read.
        """
        if not is_valid_work_id(work_id):
            raise ValueError(f"not a work ID: {work_id!r}")
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        if not isinstance(percent, int) or isinstance(percent, bool) \
                or not 0 <= percent <= 100:
            raise ValueError("percent must be an integer from 0 to 100")
        if not isinstance(note, str):
            raise ValueError("note must be text")
        if work_id not in self.entries and len(self.entries) >= MAX_ENTRIES:
            raise ValueError(f"reading state is full ({MAX_ENTRIES} works)")
        if status == "finished":
            percent = 100
        elif percent == 100:
            status = "finished"
        elif percent > 0 and status == "want":
            status = "reading"
        entry = ReadingEntry(
            work_id=work_id, status=status, percent=percent,
            note=_clean_note(note), updated=int(time.time()),
        )
        previous = self.entries.get(work_id)
        self.entries[work_id] = entry
        try:
            self._save()
        except BaseException:
            # Disk still holds the old state; memory must not claim
            # progress a restart would silently lose.
            if previous is None:
                del self.entries[work_id]
            else:
                self.entries[work_id] = previous
            raise
        return entry

    def clear(self, work_id: str) -> bool:
        """Forget one work's progress. True if there was any."""
        previous = self.entries.pop(work_id, None)
        if previous is None:
            return False
        try:
            self._save()
        except BaseException:
            self.entries[work_id] = previous
            raise
        return True

    def by_status(self, status: str) -> list[ReadingEntry]:
        """Entries with one status, most recently touched first."""
        return sorted(
            (e for e in self.entries.values() if e.status == status),
            key=lambda e: e.updated, reverse=True,
        )
