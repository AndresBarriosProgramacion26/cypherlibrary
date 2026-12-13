"""Full-text index authentication: a copied index must not speak
for books it never read.

Re-verifying held bytes proves the book is intact; it says nothing
about whether cached segments came from that book. Before this
hardening, a planted ``fulltext_index.json`` naming a held work
could attribute invented words to it (search hit, fabricated
snippet) and, with empty segments, hide its real text. Persisted
entries now carry an HMAC under a random local key that never
travels with the index; unauthenticated entries are dropped and
the work is re-extracted.
"""

import json
import os
import stat

from cypherlibrary import Identity, Node
from cypherlibrary.fulltext import (
    INDEX_FILENAME,
    INDEX_FORMAT,
    INDEX_KEY_FILENAME,
    MAX_INDEX_WORKS,
    FullTextIndex,
)


def add(node, curator, data, title):
    return node.add_work(
        data, curator, title=title, author="Autora Exemplo",
        language="pt", license="Public domain", format="txt",
    )


def plant(tmp_path, entries):
    (tmp_path / INDEX_FILENAME).write_text(json.dumps(
        {"format": INDEX_FORMAT, "entries": entries}))


def test_planted_index_cannot_attribute_invented_text(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    record = add(node, curator, "conteúdo real aqui".encode(), "Real")
    # A well-shaped entry for a held work, words the work never had.
    plant(tmp_path, [{"work_id": record.work_id, "format": "txt",
                      "segments": [["", "palavra inventada plantada"]]}])
    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 0
    assert reopened.search_full_text("inventada").hits == []
    assert reopened.search_full_text("real").hits


def test_planted_empty_entry_cannot_hide_real_text(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    record = add(node, curator, "farol na costa".encode(), "Farol")
    assert node.search_full_text("farol").hits  # caches + mints key
    # Same shelf, index edited to empty segments (MAC now wrong).
    data = json.loads((tmp_path / INDEX_FILENAME).read_text())
    data["entries"][0]["segments"] = []
    (tmp_path / INDEX_FILENAME).write_text(json.dumps(data))
    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 0
    assert reopened.search_full_text("farol").hits  # re-extracted
    assert record.work_id


def test_index_without_its_key_is_not_trusted(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    add(node, curator, "texto guardado".encode(), "Guardado")
    assert node.search_full_text("guardado").hits
    key_file = tmp_path / INDEX_KEY_FILENAME
    assert key_file.exists()
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    # The index travels (copied shelf, restored backup) but the key
    # does not: entries stop verifying and are re-extracted.
    key_file.unlink()
    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 0
    assert reopened.search_full_text("guardado").hits
    # A fresh key was minted for the re-extracted entry.
    assert key_file.exists()
    again = Node(name="idx", path=tmp_path)
    assert len(again.fulltext_index) == 1


def test_symlinked_or_damaged_key_authenticates_nothing(tmp_path):
    curator = Identity.generate()
    node = Node(name="idx", path=tmp_path)
    add(node, curator, "texto selado".encode(), "Selado")
    assert node.search_full_text("selado").hits
    key_file = tmp_path / INDEX_KEY_FILENAME
    real_key = key_file.read_text()
    key_file.unlink()
    elsewhere = tmp_path / "elsewhere.key"
    elsewhere.write_text(real_key)
    os.symlink(elsewhere, key_file)
    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 0
    assert reopened.search_full_text("selado").hits
    # Damaged key contents: same, entries re-extract, never trusted.
    key_file.unlink()
    key_file.write_text("not hex at all")
    reopened = Node(name="idx", path=tmp_path)
    assert len(reopened.fulltext_index) == 0
    assert reopened.search_full_text("selado").hits


def test_junk_entries_cannot_crowd_out_real_ones(tmp_path):
    index = FullTextIndex(tmp_path)
    wid = "cl1-" + format(7, "064x")
    index.put(wid, "txt", [("", "farol")])
    index.save_if_dirty()
    data = json.loads((tmp_path / INDEX_FILENAME).read_text())
    junk = [{"work_id": "cl1-" + format(n, "064x"), "format": "txt",
             "segments": [["", "lixo"]], "mac": "0" * 64}
            for n in range(1000, 1000 + MAX_INDEX_WORKS + 50)]
    data["entries"] = junk + data["entries"]
    (tmp_path / INDEX_FILENAME).write_text(json.dumps(data))
    reopened = FullTextIndex(tmp_path)
    assert reopened.get(wid, "txt") == [("", "farol")]


def test_mac_binds_work_format_and_segments(tmp_path):
    index = FullTextIndex(tmp_path)
    wid = "cl1-" + format(7, "064x")
    other = "cl1-" + format(8, "064x")
    index.put(wid, "txt", [("", "farol")])
    index.save_if_dirty()
    entry = json.loads(
        (tmp_path / INDEX_FILENAME).read_text())["entries"][0]
    # The same authenticated segments replayed under another work,
    # another format, or with an extra field: all refused.
    for mutated in (
        {**entry, "work_id": other},
        {**entry, "format": "md"},
        {**entry, "segments": [["", "farol editado"]]},
        {**entry, "extra": True},
        {k: v for k, v in entry.items() if k != "mac"},
    ):
        plant(tmp_path, [mutated])
        assert len(FullTextIndex(tmp_path)) == 0
    plant(tmp_path, [entry])
    assert FullTextIndex(tmp_path).get(wid, "txt") == [("", "farol")]
