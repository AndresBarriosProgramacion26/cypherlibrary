"""Reader display settings: size, typeface, spacing, theme, width.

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
exactly the fields this module writes, each holding one word
from a fixed allowlist. Anything else — extra fields, wrong types,
a value that is not an allowlisted word — falls back to the
defaults whole; a half-valid file is not half-applied. The
exceptions are files written before a setting existed, holding
exactly the older fields — two fields from before line spacing,
three from before the theme, four from before the reading width:
they load with the defaults for the
settings they predate, because refusing them would silently
discard a choice the reader already made. Those legacy shapes
are exact field sets too, not a general licence to omit fields —
a file missing any other field, or carrying an unknown one
alongside, still falls back whole. That allowlist is also what
keeps file content out of the stylesheet:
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
text it extracts; sizes, colors, and line spacing a book states
for itself remain the book's (a stated leading is an inline style
on that block, which wins over the spacing inherited from the
page). The chosen spacing also applies when printing, like the
text size; the theme and the reading width do not — print stays
black on white at the paper's own width whatever is chosen, so a
dark page never reaches paper and a narrow column never wastes it.
The width only caps the column on screens wider than it; on a
phone every width is the screen.
Browser zoom keeps working on top of it.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .statefile import read_state_json

TEXT_SIZES = ("small", "default", "large", "extra-large")
TYPEFACES = ("serif", "sans")
LINE_SPACINGS = ("compact", "default", "relaxed")
THEMES = ("system", "light", "dark")
READING_WIDTHS = ("narrow", "default", "wide")
DEFAULT_TEXT_SIZE = "default"
DEFAULT_TYPEFACE = "serif"
DEFAULT_LINE_SPACING = "default"
DEFAULT_THEME = "system"
DEFAULT_READING_WIDTH = "default"
# Two short words and their field names are a few dozen bytes;
# anything larger was not written by this module and is refused
# unread.
MAX_FILE_BYTES = 64 * 1024
FILENAME = "display.json"
_FIELDS = frozenset(
    {"text_size", "typeface", "line_spacing", "theme", "width"})
# The exact shapes written before line spacing, before the theme,
# and before the reading width existed; see above.
_LEGACY_FIELDS = frozenset(
    {"text_size", "typeface", "line_spacing", "theme"})
_OLDER_FIELDS = frozenset({"text_size", "typeface", "line_spacing"})
_OLDER_LEGACY_FIELDS = frozenset({"text_size", "typeface"})


class DisplaySettings:
    """Display choices for one shelf, persisted when it has a home."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        self.text_size = DEFAULT_TEXT_SIZE
        self.typeface = DEFAULT_TYPEFACE
        self.line_spacing = DEFAULT_LINE_SPACING
        self.theme = DEFAULT_THEME
        self.width = DEFAULT_READING_WIDTH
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
        if not isinstance(data, dict) or set(data) not in (
                _FIELDS, _LEGACY_FIELDS, _OLDER_FIELDS,
                _OLDER_LEGACY_FIELDS):
            return
        text_size = data["text_size"]
        typeface = data["typeface"]
        # Absent only in the exact legacy shapes checked above.
        line_spacing = data.get("line_spacing", DEFAULT_LINE_SPACING)
        theme = data.get("theme", DEFAULT_THEME)
        width = data.get("width", DEFAULT_READING_WIDTH)
        # Exact allowlist words only. Membership in a tuple of
        # strings also refuses non-strings, so no file value can
        # reach a class name or a stylesheet.
        if (text_size not in TEXT_SIZES or typeface not in TYPEFACES
                or line_spacing not in LINE_SPACINGS
                or theme not in THEMES
                or width not in READING_WIDTHS):
            return
        self.text_size = text_size
        self.typeface = typeface
        self.line_spacing = line_spacing
        self.theme = theme
        self.width = width

    def _save(self) -> None:
        if not self.path:
            return
        self.path.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"text_size": self.text_size, "typeface": self.typeface,
             "line_spacing": self.line_spacing, "theme": self.theme,
             "width": self.width},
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
        return (f"text-{self.text_size} font-{self.typeface} "
                f"spacing-{self.line_spacing} theme-{self.theme} "
                f"width-{self.width}")

    def set(self, text_size: str, typeface: str,
            line_spacing: str, theme: str, width: str) -> None:
        """Record new settings. Raises ValueError off the allowlists.

        All five are required, so no caller can silently reset a
        choice it did not mean to touch.
        """
        if text_size not in TEXT_SIZES:
            raise ValueError(f"text_size must be one of {TEXT_SIZES}")
        if typeface not in TYPEFACES:
            raise ValueError(f"typeface must be one of {TYPEFACES}")
        if line_spacing not in LINE_SPACINGS:
            raise ValueError(
                f"line_spacing must be one of {LINE_SPACINGS}")
        if theme not in THEMES:
            raise ValueError(f"theme must be one of {THEMES}")
        if width not in READING_WIDTHS:
            raise ValueError(f"width must be one of {READING_WIDTHS}")
        previous = (self.text_size, self.typeface,
                    self.line_spacing, self.theme, self.width)
        self.text_size = text_size
        self.typeface = typeface
        self.line_spacing = line_spacing
        self.theme = theme
        self.width = width
        try:
            self._save()
        except BaseException:
            # Disk still holds the old settings; memory must not
            # claim a choice a restart would silently lose.
            (self.text_size, self.typeface,
             self.line_spacing, self.theme, self.width) = previous
            raise
