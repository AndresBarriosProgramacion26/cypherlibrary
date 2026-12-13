"""Catalog text must not carry terminal or direction controls.

Reproduced before the fix: a signed record whose title held an
escape sequence (clear screen, OSC) and a bidirectional override
verified and synced, and `search`/`list` printed it raw — a hostile
curator could repaint the operator's terminal and make a title read
as something it is not. Collections had the same hole in their
name/description, and `add_work` stored such a record locally
without ever validating it.
"""

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import Collection, record_for_work
from cypherlibrary.cli import _printable, main as cli_main
from cypherlibrary.work import split_work

ESC = "\x1b"
BIDI = "\u202e"  # right-to-left override
DATA = b"An original short document." * 10


def make_record(**overrides):
    identity = Identity.generate()
    manifest, _ = split_work(DATA, chunk_size=128)
    kwargs = dict(title="On Preservation", author="A. Writer",
                  tags=["preservation"], format="txt")
    kwargs.update(overrides)
    return record_for_work(manifest, identity, **kwargs)


@pytest.mark.parametrize("field,value", [
    ("title", f"Safe{ESC}[2J{ESC}[H Pwned"),
    ("title", f"Report{BIDI}gnp.exe"),
    ("title", "Forged\nsecond line"),
    ("author", f"A{ESC}]52;c;AAAA\x07B"),
    ("edition", "1st\rforged"),
    ("language", "en\x07"),
    ("isbn", "978\x1b[31m"),
    ("license", f"Free{ESC}[31m to copy"),
    ("provenance", f"Copy{BIDI} from a shelf"),
    ("tags", [f"safe{ESC}[2J"]),
    ("tags", ["\u200b"]),          # zero-width space: invisible tag
    ("title", "\u200d\u200c"),     # joiners only: a blank card
    ("title", "\u00a0\u3000"),     # spaces only: also blank
])
def test_record_with_controls_never_verifies(field, value):
    record = make_record(**{field: value})
    assert not record.validate()
    assert not record.verify()
    node = Node("shelf")
    assert node.add_record(record) is False
    assert node.records == {}


def test_legitimate_typography_still_verifies():
    # Non-breaking space, ZWNJ in Persian, ZWJ in an emoji sequence,
    # and a multiline license are ordinary text, not attacks.
    record = make_record(
        title="Le\u00a0livre \U0001f468\u200d\U0001f4da",
        author="\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
        license="Free to copy.\nKeep this notice.\tThank you.",
        provenance="Author's own copy,\nscanned 2026.",
    )
    assert record.verify()


def test_collection_name_and_description_controls_refused():
    identity = Identity.generate()
    for name, description in [
        (f"Classics{ESC}[2J", ""),
        ("Classics", f"Read these{BIDI} first"),
        ("\u200d", ""),
    ]:
        collection = Collection(name=name, description=description,
                                work_ids=[])
        collection.sign_with(identity)
        assert not collection.verify()
    ok = Collection(name="Classics", description="Line one.\nLine two.",
                    work_ids=[])
    ok.sign_with(identity)
    assert ok.verify()


def test_add_work_refuses_before_touching_the_shelf():
    node = Node("shelf")
    identity = Identity.generate()
    with pytest.raises(ValueError):
        node.add_work(DATA, identity, title=f"Safe{ESC}[2J Pwned")
    assert node.records == {}
    assert node.pinned == set()
    assert node.chunks == {}
    assert node.manifests == {}


def test_cli_search_and_list_sanitize_a_legacy_shelf(tmp_path, capsys):
    # A shelf written before this validation existed may still hold
    # the hostile record on disk; printing it must not emit the
    # escape sequence either.
    source = tmp_path / "doc.txt"
    source.write_bytes(b"legacy shelf content")
    data_dir = tmp_path / "shelf"
    assert cli_main(["--data", str(data_dir), "add", str(source),
                     "--title", "Legacy Document"]) == 0
    capsys.readouterr()
    records_file = data_dir / "records.json"
    text = records_file.read_text(encoding="utf-8")
    records_file.write_text(
        text.replace("Legacy Document", f"Legacy{ESC}[2J Document"),
        encoding="utf-8")
    # The tampered record no longer verifies, so it is dropped on
    # load rather than printed — either way no escape reaches the
    # terminal.
    assert cli_main(["--data", str(data_dir), "list"]) == 0
    out = capsys.readouterr().out
    assert ESC not in out


def test_printable_keeps_typography_and_drops_controls():
    assert _printable(f"a{ESC}[2Jb{BIDI}c\nd") == "a?[2Jb?c?d"
    assert _printable("Le\u00a0livre \u0645\u06cc\u200c\u062e") == \
        "Le\u00a0livre \u0645\u06cc\u200c\u062e"
