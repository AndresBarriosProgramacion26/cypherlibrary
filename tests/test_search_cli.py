from cypherlibrary import Identity, Node
from cypherlibrary.cli import main as cli_main


def library():
    node = Node("shelf")
    identity = Identity.generate()
    node.add_work(b"alpha", identity, title="The Preservation of Books",
                  author="Maria Silva", tags=["libraries", "history"], language="en")
    node.add_work(b"beta", identity, title="Ocean Charts",
                  author="Joao Pereira", tags=["maps"], language="pt")
    node.add_work(b"gamma", identity, title="Ação e Reação",
                  author="Maria Silva", tags=["ensaios"], language="pt")
    return node


def test_search_by_title_author_and_tags():
    node = library()
    assert [r.title for r in node.search("preservation")] == ["The Preservation of Books"]
    assert len(node.search("maria silva")) == 2
    assert [r.title for r in node.search("maps")] == ["Ocean Charts"]
    assert node.search("nonexistent-topic") == []
    assert node.search("") == []


def test_search_is_accent_and_case_insensitive():
    node = library()
    assert [r.title for r in node.search("ACAO")] == ["Ação e Reação"]
    assert [r.title for r in node.search("joão")] == ["Ocean Charts"]


def test_search_ranks_title_above_tags():
    node = Node("shelf")
    identity = Identity.generate()
    node.add_work(b"one", identity, title="Unrelated", tags=["preservation"])
    node.add_work(b"two", identity, title="Preservation Basics", tags=[])
    results = node.search("preservation")
    assert results[0].title == "Preservation Basics"


def test_cli_add_search_get(tmp_path, capsys):
    source = tmp_path / "doc.txt"
    source.write_bytes(b"cli roundtrip content")
    data_dir = str(tmp_path / "shelf")
    assert cli_main(["--data", data_dir, "add", str(source),
                     "--title", "CLI Document", "--author", "A. Writer"]) == 0
    out = capsys.readouterr().out
    work_id = next(line.split()[-1] for line in out.splitlines() if "work ID" in line)
    assert cli_main(["--data", data_dir, "search", "cli document"]) == 0
    assert "CLI Document" in capsys.readouterr().out
    target = tmp_path / "retrieved.txt"
    assert cli_main(["--data", data_dir, "get", work_id, "--out", str(target)]) == 0
    assert target.read_bytes() == b"cli roundtrip content"
    assert cli_main(["--data", data_dir, "stats"]) == 0
