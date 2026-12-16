"""``commons classics --publish``: held classics as a collection.

The curated list and the coverage check say what a shelf should
hold and what it does hold; publishing is the step that turns
the held classics into a signed, followable collection another
volunteer can pin and hand on. Only held works are listed, one
edition per classic, and publishing asserts the operator checked
the edition in hand — the signature proves the curator's claim,
not that the bytes are the classic.
"""

import json

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import Collection
from cypherlibrary.classics import (
    CLASSICS,
    CLASSICS_COLLECTION_NAME,
    publish_classics,
)
from cypherlibrary.cli import main as cli_main
from cypherlibrary.keystatements import (
    revoke_statement,
    rotate_statement,
)


def _add(node, identity, title, author, language, text):
    return node.add_work(
        text.encode("utf-8"), identity, title=title,
        author=author, language=language, format="txt",
        license="Public domain",
        provenance="copy supplied and checked by the operator")


def _add_dom(node, identity, language="pt", text="Capitu.\n"):
    return _add(node, identity, "Dom Casmurro",
                "Machado de Assis", language, text)


def _add_hamlet(node, identity, language="en",
                text="To be, or not to be.\n"):
    return _add(node, identity, "Hamlet",
                "William Shakespeare", language, text)


def test_publish_includes_only_held_in_list_order():
    node = Node("shelf")
    identity = Identity.generate()
    hamlet = _add_hamlet(node, identity)
    dom = _add_dom(node, identity)
    # Iracema is catalog-only: its record is here, bytes are not.
    other = Node("other")
    iracema = _add(other, Identity.generate(), "Iracema",
                   "José de Alencar", "pt", "Iracema.\n")
    assert node.add_record(iracema)
    assert not node.has_work(iracema.work_id)

    report = publish_classics(node, identity)

    assert report["collection_action"] == "created"
    assert report["name"] == CLASSICS_COLLECTION_NAME
    assert [item["title"] for item in report["included"]] == [
        "Dom Casmurro", "Hamlet"]
    assert [item["work_id"] for item in report["included"]] == [
        dom.work_id, hamlet.work_id]
    assert report["included_count"] == 2
    assert report["held"] == 2
    assert report["catalog_only"] == 1
    assert report["missing"] == len(CLASSICS) - 3
    assert report["total"] == len(CLASSICS)
    assert report["skipped_editions"] == []
    assert f"2 of {len(CLASSICS)}" in report["description"]
    assert "partial" in report["description"]
    assert "edition or translation in hand must be checked" \
        in report["description"]
    collection = node.current_collections()[0]
    assert collection.work_ids == [dom.work_id, hamlet.work_id]
    assert report["follow_id"] == collection.follow_id
    assert report["follow_id"]
    assert dom.work_id in node.pinned
    assert hamlet.work_id in node.pinned
    assert iracema.work_id not in collection.work_ids


def test_original_language_edition_is_preferred():
    node = Node("shelf")
    identity = Identity.generate()
    translation = _add_hamlet(node, identity, language="pt",
                              text="Ser ou nao ser.\n")
    original = _add_hamlet(node, identity, language="en")

    report = publish_classics(node, identity)

    assert [item["work_id"] for item in report["included"]] == [
        original.work_id]
    assert report["included"][0]["stated_language"] == "en"
    assert [item["work_id"]
            for item in report["skipped_editions"]] == [
        translation.work_id]
    assert report["skipped_editions"][0]["title"] == "Hamlet"


def test_without_original_language_smallest_work_id_wins():
    node = Node("shelf")
    identity = Identity.generate()
    english = _add_dom(node, identity, language="en",
                       text="Dom Casmurro, in English.\n")
    spanish = _add_dom(node, identity, language="es",
                       text="Dom Casmurro, en espanol.\n")

    report = publish_classics(node, identity)

    winner = min(english.work_id, spanish.work_id)
    loser = max(english.work_id, spanish.work_id)
    assert [item["work_id"] for item in report["included"]] == [
        winner]
    assert [item["work_id"]
            for item in report["skipped_editions"]] == [loser]


def test_republish_is_idempotent_and_signs_nothing():
    node = Node("shelf")
    identity = Identity.generate()
    _add_dom(node, identity)
    first = publish_classics(node, identity)
    collections_before = len(node.collections)

    second = publish_classics(node, identity)

    assert second["collection_action"] == "already-current"
    assert second["follow_id"] == first["follow_id"]
    assert second["collection_id"] == first["collection_id"]
    assert len(node.collections) == collections_before


def test_holding_another_classic_updates_the_same_series():
    node = Node("shelf")
    identity = Identity.generate()
    _add_dom(node, identity)
    first = publish_classics(node, identity)
    _add_hamlet(node, identity)

    second = publish_classics(node, identity)

    assert second["collection_action"] == "updated"
    assert second["version"] == 2
    assert second["follow_id"] == first["follow_id"]
    assert second["included_count"] == 2
    assert f"2 of {len(CLASSICS)}" in second["description"]
    current = node.current_collections()[0]
    assert current.version == 2
    assert len(current.work_ids) == 2


def test_no_held_classic_refuses_and_signs_nothing():
    node = Node("shelf")
    identity = Identity.generate()
    other = Node("other")
    record = _add_dom(other, Identity.generate())
    assert node.add_record(record)

    with pytest.raises(ValueError, match="no curated classic"):
        publish_classics(node, identity)

    assert not node.collections
    assert not node.pinned


def test_blocked_own_key_refuses_before_signing_or_pinning():
    node = Node("shelf")
    identity = Identity.generate()
    # The classic is held under another curator's record, so it
    # survives blocking the operator's own key.
    _add_dom(node, Identity.generate())
    node.block_curator(identity.public_key_hex)
    pinned_before = set(node.pinned)

    with pytest.raises(ValueError, match="blocklist"):
        publish_classics(node, identity)

    assert not node.collections
    assert node.pinned == pinned_before


def test_revoked_or_rotated_own_key_refuses():
    node = Node("shelf")
    identity = Identity.generate()
    _add_dom(node, Identity.generate())
    node.add_key_statement(revoke_statement(identity))
    with pytest.raises(ValueError, match="revoked"):
        publish_classics(node, identity)
    assert not node.collections

    node2 = Node("shelf2")
    identity2 = Identity.generate()
    successor = Identity.generate()
    _add_dom(node2, Identity.generate())
    node2.add_key_statement(rotate_statement(
        identity2, successor.public_key_hex))
    with pytest.raises(ValueError, match="rotated away"):
        publish_classics(node2, identity2)
    assert not node2.collections


def test_publishing_pins_and_clears_declined():
    node = Node("shelf")
    identity = Identity.generate()
    dom = _add_dom(node, identity)
    node.pinned.discard(dom.work_id)
    node.declined.add(dom.work_id)

    publish_classics(node, identity)

    assert dom.work_id in node.pinned
    assert dom.work_id not in node.declined

    # An already-current re-run signs nothing but still keeps:
    # publishing is the operator saying this shelf holds it.
    node.pinned.discard(dom.work_id)
    node.declined.add(dom.work_id)
    report = publish_classics(node, identity)
    assert report["collection_action"] == "already-current"
    assert dom.work_id in node.pinned
    assert dom.work_id not in node.declined


def test_forked_or_duplicated_classics_collection_refuses():
    node = Node("shelf")
    identity = Identity.generate()
    _add_dom(node, identity)
    publish_classics(node, identity)
    current = node.current_collections()[0]
    fork = Collection(
        name=CLASSICS_COLLECTION_NAME, work_ids=[],
        series=current.series, version=current.version,
        previous=current.previous)
    fork.sign_with(identity)
    node.collections[fork.collection_id] = fork
    collections_before = len(node.collections)
    with pytest.raises(ValueError, match="forked"):
        publish_classics(node, identity)
    # No second series was silently started behind the fork.
    assert len(node.collections) == collections_before

    node2 = Node("shelf2")
    identity2 = Identity.generate()
    _add_dom(node2, identity2)
    publish_classics(node2, identity2)
    node2.publish_collection(
        identity2, CLASSICS_COLLECTION_NAME, [])
    with pytest.raises(ValueError, match="more than one classics"):
        publish_classics(node2, identity2)


def test_all_classics_held_is_not_partial():
    node = Node("shelf")
    identity = Identity.generate()
    for entry in CLASSICS:
        _add(node, identity, entry.title, entry.author,
             entry.language, f"{entry.title}\n")

    report = publish_classics(node, identity)

    assert report["included_count"] == len(CLASSICS)
    assert report["missing"] == 0
    assert f"{len(CLASSICS)} of {len(CLASSICS)}" \
        in report["description"]
    assert "partial" not in report["description"]


def test_cli_publish_json_and_conflict(tmp_path, capsys):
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
                     "classics", "--publish", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["collection_action"] == "created"
    assert report["included_count"] == 1
    assert report["included"][0]["title"] == "Dom Casmurro"
    assert report["follow_id"]
    assert report["missing"] == len(CLASSICS) - 1

    assert cli_main(["--data", str(data_dir), "commons",
                     "classics", "--publish"]) == 0
    out = capsys.readouterr().out
    assert "already-current" in out
    assert report["follow_id"] in out

    with pytest.raises(SystemExit) as exit_info:
        cli_main(["--data", str(data_dir), "commons",
                  "classics", "--check", "--publish"])
    assert exit_info.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


def test_cli_publish_with_nothing_held_refuses(tmp_path, capsys):
    data_dir = tmp_path / "shelf"
    assert cli_main(["--data", str(data_dir), "commons",
                     "classics", "--publish"]) == 1
    captured = capsys.readouterr()
    assert "no curated classic is held" in captured.err
    assert "nothing was signed" in captured.err
