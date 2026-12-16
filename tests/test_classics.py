"""The curated public-domain classics list for the starter commons.

The list is curation, not a collection: it names works, says why
each is on the shelf, and states the rights basis, but bundles no
text and points at no copies. These tests hold it to that promise
— every author long enough dead for a life-plus-70 term to have
expired, no duplicates, no download addresses — and check that
``commons classics`` prints it without opening or creating a
shelf.
"""

import json
from dataclasses import replace

from cypherlibrary.classics import (
    CLASSICS,
    MAX_AUTHOR_DEATH_YEAR,
    classics_as_dicts,
    validate_classics,
)
from cypherlibrary.cli import main as cli_main


def test_bundled_list_keeps_its_invariants():
    assert validate_classics() == []
    assert len(CLASSICS) >= 12
    keys = {(entry.title.casefold(), entry.author.casefold())
            for entry in CLASSICS}
    assert len(keys) == len(CLASSICS)
    for entry in CLASSICS:
        assert entry.author_death_year <= MAX_AUTHOR_DEATH_YEAR
        assert entry.rights_basis.strip()
        assert str(entry.author_death_year) in entry.rights_basis
        assert entry.curation_note.strip()
        assert 1 <= entry.first_published_year \
            <= entry.author_death_year + 50


def test_list_mixes_portuguese_and_world_literature():
    languages = {entry.language for entry in CLASSICS}
    assert "pt" in languages
    assert len(languages) >= 4
    portuguese = [entry for entry in CLASSICS
                  if entry.language == "pt"]
    assert len(portuguese) >= 4


def test_entries_are_plain_dicts_without_copies_or_addresses():
    entries = classics_as_dicts()
    assert len(entries) == len(CLASSICS)
    for entry in entries:
        assert set(entry) == {
            "title", "author", "author_death_year",
            "first_published_year", "language", "rights_basis",
            "curation_note",
        }
        for value in entry.values():
            if isinstance(value, str):
                lowered = value.lower()
                assert "http://" not in lowered
                assert "https://" not in lowered
                assert "www." not in lowered
    # Plain data only: the whole list must survive JSON as-is.
    assert json.loads(json.dumps(entries)) == entries


def test_validation_rejects_a_bad_entry():
    good = CLASSICS[0]
    too_recent = replace(good, author_death_year=2000)
    problems = validate_classics((too_recent,))
    assert any("life-plus-70" in problem for problem in problems)

    duplicate = validate_classics((good, good))
    assert any("duplicate" in problem for problem in duplicate)

    no_rights = replace(good, rights_basis="")
    problems = validate_classics((no_rights,))
    assert any("rights_basis" in problem for problem in problems)

    with_address = replace(
        good, curation_note="get it at https://example.invalid/x")
    problems = validate_classics((with_address,))
    assert any("download address" in problem
               for problem in problems)

    assert validate_classics(()) != []


def test_cli_classics_text_creates_no_shelf(tmp_path, capsys):
    data_dir = tmp_path / "shelf-that-must-not-appear"
    assert cli_main(["--data", str(data_dir),
                     "commons", "classics"]) == 0
    out = capsys.readouterr().out
    assert not data_dir.exists()
    assert "Dom Casmurro" in out
    assert "Machado de Assis" in out
    assert "nothing here is bundled or downloaded" in out
    assert "add-many" in out
    assert "modern" in out and "translation" in out
    for entry in CLASSICS:
        assert entry.title in out


def test_cli_classics_json_creates_no_shelf(tmp_path, capsys):
    data_dir = tmp_path / "shelf-that-must-not-appear"
    assert cli_main(["--data", str(data_dir),
                     "commons", "classics", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert not data_dir.exists()
    assert report["bundled"] is False
    assert report["classics"] == classics_as_dicts()
    assert "nothing is bundled or downloaded" in report["note"]
