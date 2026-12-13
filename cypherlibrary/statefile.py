"""Bounded, symlink-safe reading and writing of shelf state files.

A shelf directory travels: backups are restored, folders are copied
between machines, a starter shelf is handed to a volunteer. The JSON
state files inside it therefore arrive as hostile input, exactly like
a peer's catalog, and loading them must be bounded like any other
ingest: a file is size-capped before it is parsed (and the read
itself is capped, so a file that grows between the size check and
the read is still refused), deeply nested JSON is refused as a
plain ``ValueError`` instead of crashing the shelf with
``RecursionError``, and a non-regular file (a device, a FIFO) is
refused instead of being read forever.

Saving is the mirror image. Writing straight into ``records.json``
truncates the only copy before the new bytes land, so a crash
mid-save corrupts the shelf, and it follows a symlink planted at
that name, overwriting whatever the link points at and leaving the
state file itself a link to somewhere else. State is therefore
written to an exclusively created temporary file in the same
directory (unpredictable name, so a planted symlink at a guessed
temporary name is never followed) and renamed over the target: the
rename replaces a planted symlink itself rather than its target,
and a reader sees either the whole old file or the whole new one.

The same nesting bound guards every other JSON ingest in the
project (peer catalogs, bundles, fetch lists, blocklists, relay
bodies, backup manifests, and the rest) through
:func:`loads_bounded_json`: nesting past the cap is a plain
``ValueError`` each caller turns into its own named refusal, never
a ``RecursionError`` traceback — and because the cap sits far
below the parser's stack, a structure that parses also cannot
crash later recursive handling (canonicalisation, ``asdict``
deep-copies, equality) with a deeply nested value hidden inside
an otherwise valid entry.

Honest limit: whoever can write the shelf directory can still
replace a state file outright, as they can the shelf itself. This
module bounds what a hostile or damaged file can do to the process
loading or saving it; it does not make the directory trustworthy.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path

# State files are JSON the shelf wrote itself; a file far beyond any
# size the caps elsewhere allow is not parsed into memory unbounded.
# 256 MiB is generous for a catalog of signed records and is the cap
# doctor and repair already applied; the node now applies it too, so
# the three agree on what a shelf may contain.
MAX_STATE_FILE_BYTES = 256 * 1024**2

# Every JSON shape this project legitimately ingests nests only a
# handful of levels (a commons package wrapping a bundle wrapping
# records wrapping tag lists is about the deepest). 100 is generous
# headroom over that and far below the depth where the parser, or
# later recursive handling of the parsed value, exhausts the stack.
MAX_JSON_DEPTH = 100


class JsonNestingError(ValueError):
    """JSON nested past ``MAX_JSON_DEPTH``.

    A ``ValueError`` like the parser's own ``JSONDecodeError``, so
    callers that already refuse invalid JSON with a named error
    refuse this the same way; callers that want to name the nesting
    specifically can catch this type first.
    """


def loads_bounded_json(data: str | bytes | bytearray) -> object:
    """``json.loads`` with a nesting-depth cap, for hostile input.

    Raises ``UnicodeDecodeError`` for non-UTF-8 bytes and
    ``json.JSONDecodeError`` for malformed JSON, exactly as
    decoding then parsing did before, and ``JsonNestingError``
    when containers nest past ``MAX_JSON_DEPTH`` — including the
    extreme case the parser itself cannot stack, which it reports
    as ``RecursionError``. The depth check walks the parsed value
    iteratively, so checking cannot recurse either, and it runs
    before any caller touches the structure.
    """
    if isinstance(data, (bytes, bytearray)):
        data = bytes(data).decode("utf-8")
    try:
        value = json.loads(data)
    except RecursionError as error:
        raise JsonNestingError(
            f"JSON is nested too deeply (over {MAX_JSON_DEPTH} "
            f"levels); refusing to parse it"
        ) from error
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > MAX_JSON_DEPTH:
            raise JsonNestingError(
                f"JSON is nested too deeply (over {MAX_JSON_DEPTH} "
                f"levels); refusing to parse it"
            )
        if isinstance(item, dict):
            stack.extend(
                (child, depth + 1) for child in item.values()
                if isinstance(child, (dict, list))
            )
        elif isinstance(item, list):
            stack.extend(
                (child, depth + 1) for child in item
                if isinstance(child, (dict, list))
            )
    return value


def read_state_json(
    file: str | Path, max_bytes: int = MAX_STATE_FILE_BYTES
) -> object:
    """Parse a state file's JSON under a size cap.

    Raises ``OSError`` when the file cannot be read and
    ``ValueError`` when it is not a regular file, is larger than
    ``max_bytes``, is not UTF-8 JSON, or is nested past
    ``MAX_JSON_DEPTH``. Callers decide whether that is fatal (the
    fail-closed operator-choice files) or a skip (derived state).
    """
    path = Path(file)
    info = path.stat()  # follows a link: the target must be a file
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"{path.name} is not a regular file")
    if info.st_size > max_bytes:
        raise ValueError(
            f"{path.name} is {info.st_size} bytes, larger than the "
            f"{max_bytes}-byte state-file limit; refusing to parse it"
        )
    with path.open("rb") as handle:
        # Capped read: a file that grew past the limit after the
        # size check is refused, never parsed whole.
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(
            f"{path.name} grew past the {max_bytes}-byte state-file "
            f"limit while being read; refusing to parse it"
        )
    try:
        return loads_bounded_json(raw)
    except JsonNestingError as error:
        raise ValueError(
            f"{path.name} is nested too deeply to be state this "
            f"shelf wrote"
        ) from error
    except UnicodeDecodeError as error:
        raise ValueError(f"{path.name} is not UTF-8 text") from error


def write_state_bytes(file: str | Path, payload: bytes) -> None:
    """Replace a state file's contents atomically.

    The payload lands in an exclusively created temporary file in
    the same directory and is renamed over the target, so a crash
    mid-write leaves the old file intact and a symlink planted at
    the target name is replaced itself, never followed onto its
    target. An existing regular file's permissions are kept; a new
    file is created readable only by its owner until the rename,
    then given the usual 0644 the shelf's state files have always
    had (the catalog is meant to be served; private state such as
    reading progress keeps its own stricter writer).
    """
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = 0o644
    try:
        info = path.lstat()
    except OSError:
        info = None
    if info is not None and stat.S_ISREG(info.st_mode):
        mode = stat.S_IMODE(info.st_mode)
    handle, tmp = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}-", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_state_text(file: str | Path, payload: str) -> None:
    """``write_state_bytes`` for text, encoded as UTF-8."""
    write_state_bytes(file, payload.encode("utf-8"))
