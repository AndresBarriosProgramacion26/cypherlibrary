"""Reader display settings: text size and typeface, kept locally.

Reading comfort is personal and local only, like reading progress:
the choice lives in ``display.json`` beside the node's other state
(in memory when the node is), is never signed, never synced, never
gossiped, and never bundled — how large someone sets their type is
nobody else's business. It is per shelf, not per person: there are
no accounts, so everyone reading from this shelf shares the setting.

The file can still arrive from elsewhere — a restored backup, a
copied shelf — so loading treats it as hostile input, exactly like
``reading.json``: size-capped before parsing, deeply nested JSON
refused rather than crashing the reader, and the content must be
exactly the two fields this module writes, each holding one word
from a fixed allowlist. Anything else — extra fields, wrong types,
a value that is not an allowlisted word — falls back to the
defaults whole; a half-valid file is not half-applied. That
allowlist is also what keeps file content out of the stylesheet:
only the fixed words below ever map to fixed CSS classes the
reader defines, so a planted value like a CSS fragment is refused
as a word, never interpolated as style.

Saving writes through an exclusively created temporary file (mode
0600 — personal state, like reading progress) and renames it over
``display.json``, so a planted symlink at a predictable temporary
name is never followed and the saved file is never a symlink to
somewhere else; if saving fails, the in-memory settings roll back
to match what is still on disk.

Honest limits: the setting styles the reader's own chrome and the
text it extracts; sizes and colors a book states for itself remain
the book's. Browser zoom keeps working on top of it.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .statefile import read_state_json

TEXT_SIZES = ("small", "default", "large", "extra-large")
TYPEFACES = ("serif", "sans")
DEFAULT_TEXT_SIZE = "default"
DEFAULT_TYPEFACE = "serif"
# Two short words and their field names are a few dozen bytes;
# anything larger was not written by this module and is refused
# unread.
MAX_FILE_BYTES = 64 * 1024
FILENAME = "display.json"
_FIELDS = frozenset({"text_size", "typeface"})


class DisplaySettings:
    """Text size/typeface for one shelf, persisted when it has a home."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        self.text_size = DEFAULT_TEXT_SIZE
        self.typeface = DEFAULT_TYPEFACE
        if self.path:
            self._load()

    def _file(self) -> Path:
        assert self.path is not None
        return self.path / FILENAME

    def _load(self) -> None:
        try:
            # Shared bounded reader: a symlink planted at
            # display.json is refused unfollowed, and a FIFO swap
            # cannot hang the load.
            data = read_state_json(self._file(), MAX_FILE_BYTES)
        except (OSError, ValueError):
            # Absent, corrupt, oversized, a symlink, or nested
            # past the depth cap: defaults, books unaffected.
            return
        if not isinstance(data, dict) or set(data) != _FIELDS:
            return
        text_size = data["text_size"]
        typeface = data["typeface"]
        # Exact allowlist words only. Membership in a tuple of
        # strings also refuses non-strings, so no file value can
        # reach a class name or a stylesheet.
        if text_size not in TEXT_SIZES or typeface not in TYPEFACES:
            return
        self.text_size = text_size
        self.typeface = typeface

    def _save(self) -> None:
        if not self.path:
            return
        self.path.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"text_size": self.text_size, "typeface": self.typeface},
            ensure_ascii=False, indent=1,
        )
        # Write-then-replace so a crash mid-save cannot truncate
        # the only copy. The temporary file is created exclusively
        # (mkstemp, mode 0600) under an unpredictable name: a
        # symlink planted at a fixed temporary name must not
        # redirect the write onto another file, and personal
        # state stays owner-only.
        handle, tmp = tempfile.mkstemp(
            dir=self.path, prefix=".display-", suffix=".tmp")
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

    def body_class(self) -> str:
        """The fixed CSS classes for the current settings.

        Built only from the allowlisted words, so the result is
        one of a handful of known strings whatever the file held.
        """
        return f"text-{self.text_size} font-{self.typeface}"

    def set(self, text_size: str, typeface: str) -> None:
        """Record new settings. Raises ValueError off the allowlists."""
        if text_size not in TEXT_SIZES:
            raise ValueError(f"text_size must be one of {TEXT_SIZES}")
        if typeface not in TYPEFACES:
            raise ValueError(f"typeface must be one of {TYPEFACES}")
        previous = (self.text_size, self.typeface)
        self.text_size = text_size
        self.typeface = typeface
        try:
            self._save()
        except BaseException:
            # Disk still holds the old settings; memory must not
            # claim a choice a restart would silently lose.
            self.text_size, self.typeface = previous
            raise
