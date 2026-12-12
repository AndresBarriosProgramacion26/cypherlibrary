"""Persistent full-text index: derived local cache, never a shadow copy.

The index exists so repeat searches do not re-parse every EPUB/PDF.
It must never become a second, unverified copy of the shelf: entries
are used only for works still held whose bytes still verify, text
leaves with the work on unpin, and a corrupt or hostile index file
costs speed, never correctness.
"""

import json

from cypherlibrary import Identity, Node
from cypherlibrary.fulltext import (
    INDEX_FILENAME,
    INDEX_FORMAT,
    MAX_INDEX_CHARS,
    FullTextIndex,
)


def add(node, curator, data, title, fmt="txt"):
    return node.add_work(
        data, curator, title=title, author="Autora Exemplo",
        language="pt", license="Public domain", format=fmt,
    )


def test_index_persists_across_restarts(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    record = add(node, curator, "O farol guarda a costa.".encode(), "Um")
    assert node.search_full_text("farol").hits[0].record.work_id \
        == record.work_id
    index_file = tmp_path / INDEX_FILENAME
    assert index_file.exists()
    assert node.stats()["fulltext_indexed_works"] == 1

    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 1
    report = reopened.search_full_text("farol costa")
    assert [h.record.title for h in report.hits] == ["Um"]
    assert "farol" in report.hits[0].snippet


def test_unpin_drops_extracted_text(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    record = add(node, curator, "palavra que sai da prateleira".encode(),
                 "Sai")
    node.search_full_text("palavra")
    assert len(node.fulltext_index) == 1
    node.unpin(record.work_id)
    assert len(node.fulltext_index) == 0
    saved = json.loads((tmp_path / INDEX_FILENAME).read_text())
    assert saved["entries"] == []
    # Catalog record stays, but the text is gone and unsearchable.
    assert node.search_full_text("palavra").hits == []


def test_stale_entry_pruned_on_load(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    record = add(node, curator, "texto órfão no índice".encode(), "Órfão")
    node.search_full_text("texto")
    # Simulate the work leaving while the node was offline: chunks and
    # manifest gone, index entry left behind.
    (tmp_path / "manifests.json").write_text("[]")
    (tmp_path / "pinned.json").write_text("[]")
    for chunk in (tmp_path / "chunks").iterdir():
        chunk.unlink()
    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 0
    saved = json.loads((tmp_path / INDEX_FILENAME).read_text())
    assert saved["entries"] == []
    assert reopened.search_full_text("órfão").hits == []
    assert record.work_id  # record itself may remain catalog-only


def test_corrupt_and_hostile_index_files_load_empty_or_sane(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    record = add(node, curator, "conteúdo real aqui".encode(), "Real")
    index_file = tmp_path / INDEX_FILENAME

    index_file.write_text("{not json")
    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 0
    assert reopened.search_full_text("real").hits  # re-extracts fine

    # Hostile entries: bad work ID, unknown format, malformed segments,
    # and a duplicate — dropped one by one; the sane entry survives
    # only while its work is held.
    hostile = {
        "format": INDEX_FORMAT,
        "entries": [
            {"work_id": "cl1-" + "0" * 64, "format": "txt",
             "segments": [["", "inventado"]]},
            {"work_id": record.work_id, "format": "exe",
             "segments": [["", "inventado"]]},
            {"work_id": record.work_id, "format": "txt",
             "segments": [["", 42]]},
            {"work_id": "not-a-work", "format": "txt",
             "segments": [["", "inventado"]]},
            "junk",
        ],
    }
    index_file.write_text(json.dumps(hostile))
    reopened = Node(name="idx", path=tmp_path)
    # The all-zeros ID names no held work, so load pruning drops it;
    # nothing hostile is searchable.
    assert len(reopened.fulltext_index) == 0
    assert reopened.search_full_text("inventado").hits == []
    assert reopened.search_full_text("real").hits


def test_tampered_chunk_not_searched_from_cache(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    add(node, curator, "farol íntegro".encode(), "Íntegro")
    assert node.search_full_text("farol").hits
    # Corrupt the held bytes in memory after indexing: verification
    # runs before the cache is trusted, so the work is skipped and
    # its cache entry dropped, not served from the index.
    cid = next(iter(node.chunks))
    node.chunks[cid] = b"bytes adulterados"
    report = node.search_full_text("farol")
    assert report.hits == [] and report.skipped == 1
    assert len(node.fulltext_index) == 0


def test_index_budgets_evict_oldest(tmp_path):
    index = FullTextIndex(tmp_path)
    wid = lambda n: "cl1-" + format(n, "064x")  # noqa: E731
    index.put(wid(1), "txt", [("", "a" * 100)])
    index.put(wid(2), "txt", [("", "b" * 100)])
    # A single work larger than the whole budget is not cached.
    index.put(wid(3), "txt", [("", "c" * (MAX_INDEX_CHARS + 1))])
    assert index.get(wid(3), "txt") is None
    assert index.get(wid(1), "txt") is not None
    # Wrong format never hits; discard and retain behave.
    assert index.get(wid(1), "pdf") is None
    index.discard(wid(1))
    index.retain(set())
    assert len(index) == 0
    index.save_if_dirty()
    assert json.loads((tmp_path / INDEX_FILENAME).read_text())["entries"] \
        == []
