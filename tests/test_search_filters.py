import pytest

from cypherlibrary import Identity, Node, SearchFilters
from cypherlibrary.cli import main as cli_main
from cypherlibrary.reader import Reader


def library():
    node = Node("shelf")
    ana = Identity.generate()
    bob = Identity.generate()
    node.add_work(b"one", ana, title="Dom Casmurro",
                  author="Machado de Assis", year=1899, language="pt",
                  format="epub", tags=["romance", "clássico"])
    node.add_work(b"two", ana, title="Papéis Avulsos",
                  author="Machado de Assis", year=1882, language="pt",
                  format="pdf", tags=["contos"])
    node.add_work(b"three", bob, title="Ocean Charts",
                  author="João Pereira", year=2001, language="en",
                  format="pdf", tags=["maps"])
    node.add_work(b"four", bob, title="Undated Notes",
                  author="João Pereira", language="en", format="txt")
    return node, ana, bob


def titles(records):
    return [r.title for r in records]


def test_filters_browse_without_a_query():
    node, _, _ = library()
    assert titles(node.search("", filters=SearchFilters(
        languages=("pt",)))) == ["Dom Casmurro", "Papéis Avulsos"]
    # Within a facet any value matches; across facets all must.
    assert len(node.search("", filters=SearchFilters(
        languages=("pt", "en"), formats=("pdf",)))) == 2
    assert node.search("") == []


def test_filters_narrow_a_query_and_match_accents():
    node, _, _ = library()
    assert titles(node.search("machado", filters=SearchFilters(
        formats=(".EPUB",)))) == ["Dom Casmurro"]
    assert titles(node.search("", filters=SearchFilters(
        tags=("CLASSICO",)))) == ["Dom Casmurro"]
    assert titles(node.search("", filters=SearchFilters(
        author="joao pereira"))) == ["Ocean Charts", "Undated Notes"]


def test_year_range_excludes_undated_works():
    node, _, _ = library()
    assert titles(node.search("", filters=SearchFilters(
        year_from=1850, year_to=1900))) == [
        "Dom Casmurro", "Papéis Avulsos"]
    # The undated work is not guessed into any range.
    assert titles(node.search("", filters=SearchFilters(
        year_from=1900))) == ["Ocean Charts"]


def test_curator_filter_by_key_or_prefix():
    node, ana, _ = library()
    assert len(node.search("", filters=SearchFilters(
        curator=ana.public_key_hex))) == 2
    assert len(node.search("", filters=SearchFilters(
        curator=ana.public_key_hex[:12]))) == 2


def test_held_only_comes_from_the_shelf_not_the_caller():
    node, _, _ = library()
    other = Node("other")
    for record in list(node.records.values()):
        other.add_record(record)
    assert other.search("", filters=SearchFilters(held_only=True)) == []
    # Even a caller-supplied held set is replaced by the node's own.
    forged = SearchFilters(
        held_only=True,
        held_work_ids=frozenset(r.work_id for r in other.records.values()))
    assert other.search("", filters=forged) == []
    assert len(node.search("", filters=SearchFilters(
        held_only=True))) == 4


def test_malformed_filters_are_errors_not_empty_results():
    with pytest.raises(ValueError):
        SearchFilters(year_from=2000, year_to=1900)
    with pytest.raises(ValueError):
        SearchFilters(curator="abc")          # too short to mean anyone
    with pytest.raises(ValueError):
        SearchFilters(curator="zzzzzzzz")     # not hex
    with pytest.raises(ValueError):
        SearchFilters(languages=("",))
    with pytest.raises(ValueError):
        SearchFilters(year_from=True)


def test_cli_search_filters(tmp_path, capsys):
    data_dir = str(tmp_path / "shelf")
    source = tmp_path / "livro.txt"
    source.write_bytes(b"conteudo")
    assert cli_main(["--data", data_dir, "add", str(source),
                     "--title", "Livro Antigo", "--language", "pt",
                     "--year", "1899"]) == 0
    capsys.readouterr()
    assert cli_main(["--data", data_dir, "search",
                     "--language", "pt", "--year-to", "1900"]) == 0
    assert "Livro Antigo" in capsys.readouterr().out
    assert cli_main(["--data", data_dir, "search",
                     "--language", "en"]) == 0
    assert "No matches" in capsys.readouterr().out
    assert cli_main(["--data", data_dir, "search",
                     "--year-from", "2000", "--year-to", "1900"]) == 2
    assert cli_main(["--data", data_dir, "search"]) == 2
    assert cli_main(["--data", data_dir, "search", "livro",
                     "--full-text", "--language", "pt"]) == 2


def test_reader_search_filters_and_hostile_values():
    node, _, _ = library()
    reader = Reader(node)
    page = reader.search("", filters=SearchFilters(
        languages=("pt",), formats=("pdf",))).decode()
    assert "Papéis Avulsos" in page
    assert "Dom Casmurro" not in page
    # Filter values echoed into the form are escaped like metadata.
    page = reader.search("", filters=SearchFilters(
        author='"><script>alert(1)</script>')).decode()
    assert "<script>" not in page
    page = reader.search("x", error="year from must be a year").decode()
    assert "Nothing was searched" in page
