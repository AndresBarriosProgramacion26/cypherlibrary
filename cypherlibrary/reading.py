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
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .work import is_valid_work_id

STATUSES = ("want", "reading", "finished")
MAX_NOTE_LENGTH = 500
MAX_ENTRIES = 10_000
FILENAME = "reading.json"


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
        if not isinstance(data, dict):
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
                or updated < 0:
            return None
        return cls(work_id, status, percent, note, updated)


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
            data = json.loads(self._file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return  # absent or corrupt: start empty, books unaffected
        if not isinstance(data, list):
            return
        for item in data[:MAX_ENTRIES]:
            entry = ReadingEntry.from_dict(item)
            if entry is not None:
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
        # only copy of the reader's place in every book.
        tmp = self._file().with_suffix(".json.tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, self._file())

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
        self.entries[work_id] = entry
        self._save()
        return entry

    def clear(self, work_id: str) -> bool:
        """Forget one work's progress. True if there was any."""
        if self.entries.pop(work_id, None) is None:
            return False
        self._save()
        return True

    def by_status(self, status: str) -> list[ReadingEntry]:
        """Entries with one status, most recently touched first."""
        return sorted(
            (e for e in self.entries.values() if e.status == status),
            key=lambda e: e.updated, reverse=True,
        )
