"""The curated classics, shelf-ready: one public-domain source
copy per classic (five tomes for Les Misérables) as a fetch
list the operator can review and apply, so the starter shelf
is completable instead of only listable. Multi-volume titles
match, check, and publish volume by volume."""

import json
from pathlib import Path

from cypherlibrary import Identity, Node
from cypherlibrary.classics import (
    CLASSICS,
    CLASSIC_SOURCES,
    check_classics,
    classics_fetch_list,
    publish_classics,
    validate_classic_sources,
)
from cypherlibrary.fetchlist import parse_fetch_list

ROOT = Path(__file__).resolve().parent.parent


def test_sources_cover_every_classic_and_keep_their_word():
    assert validate_classic_sources() == []
    assert len(CLASSIC_SOURCES) == sum(
        entry.volumes for entry in CLASSICS)
    covered = {source.classic_title
               for source in CLASSIC_SOURCES}
    assert covered == {entry.title for entry in CLASSICS}


def test_fetch_list_parses_with_every_entry_ready():
    document = classics_fetch_list()
    assert document["format"] == "cypherlibrary-fetch-list/1"
    plan = parse_fetch_list(
        json.dumps(document).encode("utf-8"))
    assert len(plan.entries) == len(CLASSIC_SOURCES)
    assert plan.skipped == []
    for entry in plan.ready:
        assert entry.url.startswith("https://")
        assert entry.title and entry.author
        assert "public domain" in entry.license.lower()
        assert entry.provenance
        # Every source is pinned to the exact copy that was
        # fetched and checked on 2026-12-16, so a later fetch
        # refuses different bytes instead of signing them.
        assert len(entry.sha256) == 64
        assert entry.size > 0


def test_shipped_fetch_list_file_matches_the_sources():
    shipped = json.loads(
        (ROOT / "classics-fetch-list.json").read_text(
            encoding="utf-8"))
    assert shipped == classics_fetch_list()
    plan = parse_fetch_list(
        (ROOT / "classics-fetch-list.json").read_bytes())
    assert plan.skipped == []


def test_translations_are_named_and_originals_stay_original():
    by_classic = {}
    for source in CLASSIC_SOURCES:
        by_classic.setdefault(source.classic_title,
                              []).append(source)
    for entry in CLASSICS:
        for source in by_classic[entry.title]:
            if source.language != entry.language:
                assert "translation" in \
                    source.edition.lower()
                assert "not the" in source.edition.lower()
    russian = [s for s in CLASSIC_SOURCES
               if s.classic_title in ("Crime and Punishment",
                                      "War and Peace")]
    assert {s.language for s in russian} == {"en"}
    french = by_classic["Les Misérables"]
    assert len(french) == 5
    assert {s.language for s in french} == {"fr"}


def _add(node, identity, title, author, language, text):
    return node.add_work(
        text.encode("utf-8"), identity, title=title,
        author=author, language=language, format="txt",
        license="Public domain",
        provenance="copy supplied and checked by the operator")


def test_volume_titles_match_and_publish_every_tome():
    node = Node("shelf")
    identity = Identity.generate()
    tomes = []
    for number, name in enumerate(
            ("Fantine", "Cosette", "Marius",
             "L'idylle rue Plumet", "Jean Valjean"), start=1):
        roman = ("I", "II", "III", "IV", "V")[number - 1]
        tomes.append(_add(
            node, identity,
            f"Les Misérables Tome {roman}: {name}",
            "Victor Hugo", "fr", f"Tome {number}.\n"))
    # A duplicate edition of Tome I is skipped, not shelved.
    duplicate = _add(node, identity,
                     "Les Misérables Tome I: Fantine",
                     "Victor Hugo", "fr", "Another copy.\n")

    check = check_classics(
        list(node.records.values()),
        {r.work_id for r in node.records.values()
         if node.has_work(r.work_id)})
    miserables = [item for item in check["classics"]
                  if item["title"] == "Les Misérables"][0]
    assert miserables["status"] == "held"
    assert {m["volume"] for m in miserables["matched"]} == \
        {1, 2, 3, 4, 5}

    report = publish_classics(node, identity)
    assert report["classics_included"] == 1
    assert report["included_count"] == 5
    assert [item["volume"] for item in report["included"]] == \
        [1, 2, 3, 4, 5]
    assert {item["work_id"] for item in report["included"]} == \
        {tome.work_id for tome in tomes}
    assert [item["work_id"]
            for item in report["skipped_editions"]] == \
        [duplicate.work_id]
    assert "1 of 13" in report["description"]
    collection = node.current_collections()[0]
    assert len(collection.work_ids) == 5


def test_volume_matching_refuses_sequels_and_wrong_authors():
    node = Node("shelf")
    identity = Identity.generate()
    _add(node, identity, "Les Misérables Tome VI: Invented",
         "Victor Hugo", "fr", "Not a tome.\n")
    _add(node, identity, "Les Misérables: A Commentary",
         "Victor Hugo", "fr", "About the book.\n")
    _add(node, identity, "Les Misérables Tome I: Fantine",
         "Someone Else", "fr", "Wrong author.\n")
    _add(node, identity, "Hamlet Part II",
         "William Shakespeare", "en", "No sequel.\n")

    check = check_classics(
        list(node.records.values()),
        {r.work_id for r in node.records.values()
         if node.has_work(r.work_id)})
    by_title = {item["title"]: item
                for item in check["classics"]}
    assert by_title["Les Misérables"]["status"] == "missing"
    assert by_title["Hamlet"]["status"] == "missing"
