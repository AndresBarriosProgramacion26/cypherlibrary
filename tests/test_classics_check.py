"""``commons classics --check``: curated-list coverage on a shelf.

The list alone does not put a classic on a shelf. The check
compares the list against this shelf's catalog by stated title
and author (accents and case aside) and reports each classic
held, catalog-only, or missing — so the operator can see what
to supply next instead of guessing. A match is a catalog claim,
not proof the bytes are the classic, and the report says so.
"""

import json
from dataclasses import dataclass

from cypherlibrary.classics import CLASSICS, check_classics
from cypherlibrary.cli import main as cli_main


@dataclass
class FakeRecord:
    work_id: str
    title: str
    author: str = ""
    language: str = ""


def _status(report, title):
    for item in report["classics"]:
        if item["title"] == title:
            return item
    raise AssertionError(title)


def test_empty_shelf_reports_everything_missing():
    report = check_classics([], set())
    assert report["total"] == len(CLASSICS)
    assert report["missing"] == len(CLASSICS)
    assert report["held"] == 0
    assert report["catalog_only"] == 0
    assert all(item["matched"] == []
               for item in report["classics"])


def test_held_match_ignores_accents_and_case():
    record = FakeRecord("cl1-aaa", "OS SERTOES",
                        "euclides da cunha", "pt")
    report = check_classics([record], {"cl1-aaa"})
    item = _status(report, "Os Sertões")
    assert item["status"] == "held"
    assert item["matched"][0]["work_id"] == "cl1-aaa"
    assert item["matched"][0]["held"] is True
    assert report["held"] == 1


def test_catalog_only_when_bytes_are_not_here():
    record = FakeRecord("cl1-bbb", "Dom Casmurro",
                        "Machado de Assis", "pt")
    report = check_classics([record], set())
    item = _status(report, "Dom Casmurro")
    assert item["status"] == "catalog-only"
    assert report["catalog_only"] == 1


def test_title_alone_never_matches():
    wrong_author = FakeRecord("cl1-ccc", "Hamlet",
                              "Someone Else", "en")
    no_author = FakeRecord("cl1-ddd", "Iracema", "", "pt")
    report = check_classics([wrong_author, no_author],
                            {"cl1-ccc", "cl1-ddd"})
    assert _status(report, "Hamlet")["status"] == "missing"
    assert _status(report, "Iracema")["status"] == "missing"


def test_subtitle_head_and_full_author_name_match():
    record = FakeRecord(
        "cl1-eee", "Frankenstein", "Mary Shelley", "en")
    full_name = FakeRecord(
        "cl1-fff", "Dom Casmurro",
        "Joaquim Maria Machado de Assis", "pt")
    report = check_classics([record, full_name],
                            {"cl1-eee", "cl1-fff"})
    frankenstein = _status(
        report, "Frankenstein; or, The Modern Prometheus")
    assert frankenstein["status"] == "held"
    assert _status(report, "Dom Casmurro")["status"] == "held"


def test_translation_under_another_title_does_not_match():
    record = FakeRecord("cl1-ggg", "Crime e Castigo",
                        "Fyodor Dostoevsky", "pt")
    report = check_classics([record], {"cl1-ggg"})
    assert _status(report, "Crime and Punishment")["status"] \
        == "missing"
    assert "another title" in report["note"]


def test_multiple_editions_one_held_wins():
    catalog_only = FakeRecord("cl1-hhh", "Os Maias",
                              "Eça de Queirós", "pt")
    held = FakeRecord("cl1-iii", "Os Maias",
                      "Eca de Queiros", "pt")
    report = check_classics([catalog_only, held], {"cl1-iii"})
    item = _status(report, "Os Maias")
    assert item["status"] == "held"
    assert [match["work_id"] for match in item["matched"]] == \
        ["cl1-hhh", "cl1-iii"]


def test_cli_check_on_fresh_shelf(tmp_path, capsys):
    data_dir = tmp_path / "shelf"
    assert cli_main(["--data", str(data_dir), "commons",
                     "classics", "--check"]) == 0
    out = capsys.readouterr().out
    assert f"0 held, 0 catalog-only, {len(CLASSICS)} missing" \
        in out
    assert "[missing] Dom Casmurro" in out


def test_cli_check_after_adding_a_classic(tmp_path, capsys):
    data_dir = tmp_path / "shelf"
    book = tmp_path / "dom-casmurro.txt"
    book.write_text("Capitu traiu ou nao traiu.\n",
                    encoding="utf-8")
    assert cli_main([
        "--data", str(data_dir), "add", str(book),
        "--title", "Dom Casmurro",
        "--author", "Machado de Assis",
        "--language", "pt",
        "--license", "Public domain",
    ]) == 0
    capsys.readouterr()
    assert cli_main(["--data", str(data_dir), "commons",
                     "classics", "--check", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["held"] == 1
    assert report["missing"] == len(CLASSICS) - 1
    item = _status(report, "Dom Casmurro")
    assert item["status"] == "held"
    assert item["matched"][0]["language"] == "pt"
