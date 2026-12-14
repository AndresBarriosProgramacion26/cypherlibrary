"""CCITT two-dimensional decoding must stay linear in the width.

Reproduced before the fix: ``_decode_2d_row`` rescanned the
reference row's changing elements from the start for every mode
code, so an alternating reference row made each row quadratic in
the stated width — 0.026s / 0.098s / 0.397s / 1.514s at widths
1,000 / 2,000 / 4,000 / 8,000, quadrupling per doubling. At the
reader's caps (20,000 columns, 16M pixels, 8 MiB stream) a
two-megabyte Group 4 stream of alternating rows obeyed every
stated cap and still cost hours of CPU to serve one image. The
decoder now walks the changing elements with an index that only
advances (a0 never moves backwards), so a row costs time
proportional to its width and mode count.

The differential test below generates random valid two-dimensional
rows against random reference rows, computing the expected row with
the plain full-scan reading of the mode semantics, so the walking
index cannot quietly change what any mode means.
"""

import random
import time

from cypherlibrary.ccitt import (
    _BLACK_TERMINATING,
    _WHITE_TERMINATING,
    decode_ccitt,
)

_MODE_BITS = {
    "pass": "0001",
    "horizontal": "001",
    -3: "0000010",
    -2: "000010",
    -1: "010",
    0: "1",
    1: "011",
    2: "000011",
    3: "0000011",
}


def _pack(bits):
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8, "big") if bits else b""


def _run_bits(black, run):
    table = _BLACK_TERMINATING if black else _WHITE_TERMINATING
    return table[run]


def _row_bits(row):
    """Encode one row as horizontal modes from an all-white
    reference: alternating white/black runs, white first."""
    bits = ""
    at = 0
    while at < len(row):
        # A horizontal mode carries a white run and the black run
        # after it; pair them up (either run may be zero).
        white = 0
        while at + white < len(row) and not row[at + white]:
            white += 1
        black = 0
        while (at + white + black < len(row)
               and row[at + white + black]):
            black += 1
        bits += "001" + _run_bits(False, white) + _run_bits(True, black)
        at += white + black
    return bits


def _changing(row):
    changes = []
    colour = 0
    for at, pixel in enumerate(row):
        if pixel != colour:
            changes.append(at)
            colour = pixel
    changes.append(len(row))
    return changes


def _colour_after(row, change):
    if change >= len(row):
        return 1 - row[-1] if row else 1
    return row[change]


def _random_2d_row(rng, reference):
    """A random valid mode sequence against ``reference`` and the
    row it must decode to, by the full-scan mode semantics."""
    width = len(reference)
    changes = _changing(reference)
    row = bytearray(width)
    bits = ""
    a0 = -1
    filled = 0
    colour = 0
    for _ in range(4 * width + 16):
        if filled >= width:
            return bits, bytes(row)
        b1 = b2 = width
        for index, change in enumerate(changes):
            if change > a0 and _colour_after(reference, change) != colour:
                b1 = change
                b2 = changes[index + 1] \
                    if index + 1 < len(changes) else width
                break
        choices = ["horizontal"]
        choices += [offset for offset in (-3, -2, -1, 0, 1, 2, 3)
                    if filled <= b1 + offset <= width]
        if b2 >= filled:
            choices.append("pass")
        mode = rng.choice(choices)
        bits += _MODE_BITS[mode]
        if mode == "pass":
            if colour:
                row[filled:b2] = b"\x01" * (b2 - filled)
            filled = b2
            a0 = b2
        elif mode == "horizontal":
            first = rng.randint(0, width - filled)
            second = rng.randint(0, width - filled - first)
            bits += _run_bits(bool(colour), first)
            bits += _run_bits(not colour, second)
            if colour:
                row[filled:filled + first] = b"\x01" * first
            else:
                start = filled + first
                row[start:start + second] = b"\x01" * second
            filled += first + second
            a0 = filled
        else:
            a1 = b1 + mode
            if colour:
                row[filled:a1] = b"\x01" * (a1 - filled)
            filled = a1
            a0 = a1
            colour = 1 - colour
    raise AssertionError("generator did not finish the row")


def test_two_dimensional_rows_match_full_scan_semantics():
    rng = random.Random(20261213)
    for _ in range(300):
        width = rng.randint(1, 32)
        reference = bytes(rng.randint(0, 1) for _ in range(width))
        bits, expected = _random_2d_row(rng, reference)
        stream = _pack(_row_bits(reference) + bits)
        rows = decode_ccitt(stream, width, 2, k=-1)
        assert bytes(rows[0]) == reference
        assert bytes(rows[1]) == expected


def test_alternating_wide_rows_decode_in_linear_time():
    # The reproduced shape: an alternating reference row, then rows
    # of vertical-aligned modes, one mode per pixel. Before the fix
    # each such row rescanned the changing elements per mode and
    # width 8,000 alone took ~1.5s per row; the whole image below
    # would have taken well over ten seconds.
    width, height = 8_000, 10
    first = ("001" + _WHITE_TERMINATING[1]
             + _BLACK_TERMINATING[1]) * (width // 2)
    stream = _pack(first + "1" * width * (height - 1))
    started = time.perf_counter()
    rows = decode_ccitt(stream, width, height, k=-1)
    elapsed = time.perf_counter() - started
    alternating = bytes([0, 1]) * (width // 2)
    assert all(bytes(row) == alternating for row in rows)
    assert elapsed < 5.0


def test_reference_ending_in_black_keeps_sentinel_meaning():
    # All-black reference: changing elements are 0 and the width
    # sentinel. Two vertical-aligned modes repaint it exactly —
    # the sentinel must still switch back to white.
    stream = _pack("001" + _WHITE_TERMINATING[0]
                   + _BLACK_TERMINATING[8] + "11")
    rows = decode_ccitt(stream, 8, 2, k=-1)
    assert bytes(rows[0]) == b"\x01" * 8
    assert bytes(rows[1]) == b"\x01" * 8
