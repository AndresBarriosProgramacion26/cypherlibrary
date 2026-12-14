"""PDF object parsing under hostile headers.

The object scan used to ask the file for ``endobj`` again from every
header and copy everything up to it, so a few thousand fake headers
before one long tail each copied that tail — a two-megabyte file
could exhaust memory in the reader. Numbers stated with thousands
of digits raised instead of being refused. Parsing is now one
forward scan with per-object and total retained-byte budgets.
"""

from cypherlibrary import pdf_text
from cypherlibrary.pdf_text import _parse_objects


def test_fake_headers_sharing_one_long_tail_copy_nothing():
    data = (b"%PDF-1.4\n"
            + b"".join(b"%d 0 obj\n" % i for i in range(1, 4001))
            + b"x" * (2 * 1024 * 1024) + b"\nendobj\n")
    assert _parse_objects(data) == {}


def test_object_number_with_thousands_of_digits_is_refused():
    data = b"%PDF-1.4\n" + b"9" * 5000 + b" 0 obj\n<<>>\nendobj\n"
    assert _parse_objects(data) == {}


def test_length_with_thousands_of_digits_falls_back_to_endstream():
    data = (b"%PDF-1.4\n1 0 obj\n<</Length " + b"9" * 5000 +
            b">>\nstream\nabc\nendstream\nendobj\n")
    objects = _parse_objects(data)
    assert objects[1].stream == b"abc"


def test_oversized_body_is_skipped_and_later_objects_survive(monkeypatch):
    monkeypatch.setattr(pdf_text, "MAX_OBJECT_BODY_BYTES", 64)
    data = (b"%PDF-1.4\n1 0 obj\n" + b"x" * 200 + b"\nendobj\n"
            b"2 0 obj\n<< /Type /Catalog >>\nendobj\n")
    objects = _parse_objects(data)
    assert 1 not in objects
    assert b"/Catalog" in objects[2].body


def test_oversized_raw_stream_is_empty_never_truncated(monkeypatch):
    monkeypatch.setattr(pdf_text, "MAX_RAW_STREAM_BYTES", 8)
    data = (b"%PDF-1.4\n1 0 obj\n<</Length 20>>\nstream\n"
            b"0123456789abcdefghij\nendstream\nendobj\n")
    assert _parse_objects(data)[1].stream == b""


def test_retained_object_bytes_are_budgeted(monkeypatch):
    monkeypatch.setattr(pdf_text, "MAX_TOTAL_OBJECT_BYTES", 100)
    data = b"%PDF-1.4\n" + b"".join(
        b"%d 0 obj\n<< /Pad (%s) >>\nendobj\n" % (i, b"x" * 40)
        for i in range(1, 20))
    objects = _parse_objects(data)
    retained = sum(len(o.body) + len(o.stream or b"")
                   for o in objects.values())
    assert 0 < retained <= 100


def test_newest_definition_still_wins():
    data = (b"%PDF-1.4\n1 0 obj\n<< /Old true >>\nendobj\n"
            b"1 0 obj\n<< /New true >>\nendobj\n")
    assert b"/New" in _parse_objects(data)[1].body


def test_stream_containing_endobj_word_survives_via_length():
    stream = b"BT (endobj) Tj ET"
    data = (b"%%PDF-1.4\n1 0 obj\n<</Length %d>>\nstream\n%s\n"
            b"endstream\nendobj\n" % (len(stream), stream))
    assert _parse_objects(data)[1].stream == stream
