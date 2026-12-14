"""Batch ingest saves once, not once per record.

Saving rewrites every state file and rescans every chunk, so a
per-record save made syncing N works cost N full saves (measured:
300 small works, 301 saves, ~29 s). Batch paths now defer to one
final save; single adds still save immediately.
"""

from cypherlibrary.bulk import apply_bulk_import, plan_bulk_import
from cypherlibrary.identity import Identity
from cypherlibrary.node import Node


def count_saves(node):
    saves = []
    original = node._save

    def counting():
        saves.append(1)
        original()

    node._save = counting
    return saves


def make_source(tmp_path, count=12):
    source = Node("source", tmp_path / "source")
    identity = Identity.generate()
    for index in range(count):
        source.add_work(
            f"work {index} ".encode() * 10, identity,
            title=f"Work {index}", save=False,
        )
    source._save()
    return source


def test_sync_saves_once_for_the_whole_batch(tmp_path):
    source = make_source(tmp_path)
    shelf = Node("shelf", tmp_path / "shelf")
    saves = count_saves(shelf)
    report = shelf.sync_from(source)
    assert report["records"] == 12
    assert report["works"] == 12
    # One save for the ingest; gossip added nothing new.
    assert len(saves) == 1
    # And the batch really landed on disk.
    reloaded = Node("shelf", tmp_path / "shelf")
    assert len(reloaded.records) == 12
    assert len(reloaded.pinned) == 12


def test_single_adds_still_save_immediately(tmp_path):
    shelf = Node("shelf", tmp_path / "shelf")
    identity = Identity.generate()
    saves = count_saves(shelf)
    shelf.add_work(b"one work", identity, title="One")
    assert len(saves) == 1
    reloaded = Node("shelf", tmp_path / "shelf")
    assert len(reloaded.records) == 1


def test_bulk_import_saves_once(tmp_path):
    folder = tmp_path / "books"
    folder.mkdir()
    for index in range(8):
        (folder / f"book-{index}.txt").write_text(
            f"contents {index}", encoding="utf-8")
    shelf = Node("shelf", tmp_path / "shelf")
    saves = count_saves(shelf)
    plan = plan_bulk_import(folder, license="Public domain")
    report = apply_bulk_import(shelf, Identity.generate(), plan)
    assert len(report.added) == 8
    assert len(saves) == 1
    reloaded = Node("shelf", tmp_path / "shelf")
    assert len(reloaded.records) == 8
