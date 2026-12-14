"""Catalog search must not re-fold and re-tokenize the whole catalog
on every query.

Reproduced before the fix: search_records tokenized every title,
author, and tag of every record on every call, and SearchFilters
rebuilt its wanted-tag set and re-tokenized its author filter once
per record examined. A few hundred records carrying near-maximum
accented fields (all inside the catalog caps) cost most of a second
per search, and an ordinary 20,000-record catalog most of a second
too — paid again identically on the next identical search, in the
reader, for as long as anyone kept asking. Prepared record parts
are now cached (bounded by entries and characters, keyed by the
exact field values), fields are matched as joined distinct words,
filters fold their own values once, and accent folding deletes
combining marks through a translation table instead of a
per-character Python loop.
"""

import unicodedata

import pytest

from cypherlibrary import search as search_module
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.search import SearchFilters, search_records


def record(title, author="", tags=(), **kw):
    return CatalogRecord(work_id="cl1-" + "0" * 64, title=title,
                         author=author, tags=list(tags), **kw)


@pytest.fixture(autouse=True)
def clean_cache():
    with search_module._PARTS_CACHE_LOCK:
        search_module._PARTS_CACHE.clear()
        search_module._PARTS_CACHE_CHARS = 0
    yield
    with search_module._PARTS_CACHE_LOCK:
        search_module._PARTS_CACHE.clear()
        search_module._PARTS_CACHE_CHARS = 0


def naive_fold(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(c))


def test_fold_matches_the_naive_filter_across_scripts():
    samples = [
        "Ação Coração Biblioteca", "Ελληνικά", "Москва", "हिन्दी",
        "İstanbul", "ﬀ ﬁ ﬂ", "ＡＢＣ", "naïve façade señor",
        "x\U0001d165y",  # combining mark above the BMP
        "plain ascii", "", "Ångström œuvre",
    ]
    for sample in samples:
        assert search_module._fold(sample) == naive_fold(sample)


def naive_search(records, query, limit=50, filters=None):
    """The pre-fix algorithm, as the differential oracle."""
    query_tokens = search_module._tokens(query)
    if not query_tokens and not (filters and filters.active):
        return []
    scored = []
    for rec in records:
        if filters is not None and not filters.matches(rec):
            continue
        if not query_tokens:
            scored.append((0, rec.title.lower(), rec))
            continue
        fields = [
            (5, search_module._tokens(rec.title)),
            (3, search_module._tokens(rec.author)),
            (2, [t for tag in rec.tags
                 for t in search_module._tokens(tag)]),
            (1, search_module._tokens(" ".join([
                rec.language, rec.format, rec.edition, rec.isbn,
                rec.doi, str(rec.year or "")]))),
        ]
        score = 0
        for token in query_tokens:
            best = 0
            for weight, words in fields:
                if any(token in word for word in words):
                    best = max(best, weight)
            if best == 0:
                break
            score += best
        else:
            scored.append((score, rec.title.lower(), rec))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [rec for _, _, rec in scored[:limit]]


def test_search_matches_the_naive_scan():
    records = [
        record("Dom Casmurro", "Machado de Assis",
               ["romance", "clássico"], language="pt", format="epub",
               year=1899),
        record("Papéis Avulsos ação", "Machado de Assis", ["contos"],
               language="pt", format="pdf", year=1882),
        record("Ocean Charts", "João Pereira", ["maps", "ação"],
               language="en", format="pdf", year=2001),
        record("Biblioteca biblioteca BIBLIOTECA", "Ana Ação",
               ["biblioteca"] * 20, language="pt", format="txt"),
        record("Undated Notes", "João Pereira", [], language="en",
               format="txt"),
        record("978-85-0000", "Editora", ["isbn"], isbn="978850000",
               doi="10.1000/xyz", edition="2nd", year=2020),
    ]
    queries = ["machado", "acao", "biblioteca", "joao pereira",
               "pt pdf", "1899", "97885", "inexistente",
               "machado acao", "biblio", ""]
    filter_sets = [None, SearchFilters(languages=("pt",)),
                   SearchFilters(tags=("ACAO",)),
                   SearchFilters(author="joao"),
                   SearchFilters(formats=("pdf",), year_from=1900)]
    for query in queries:
        for filters in filter_sets:
            expected = naive_search(records, query, filters=filters)
            got = search_records(records, query, filters=filters)
            assert got == expected, (query, filters)


def test_repeat_search_does_not_retokenize_the_catalog(monkeypatch):
    records = [record(f"Livro único zzz{i} sobre bibliotecas",
                      f"Autor Exemplo {i}", ["história", "ensaio"],
                      language="pt", format="pdf")
               for i in range(50)]
    calls = []
    real_tokens = search_module._tokens

    def counting(text):
        calls.append(text)
        return real_tokens(text)

    monkeypatch.setattr(search_module, "_tokens", counting)
    assert len(search_records(records, "bibliotecas")) == 50
    first = len(calls)
    assert first > 50  # every record was prepared once
    calls.clear()
    assert len(search_records(records, "bibliotecas")) == 50
    # Only the query itself is tokenized the second time.
    assert calls == ["bibliotecas"]


def test_corrected_record_is_not_searched_as_its_earlier_self():
    rec = record("Título Antigo Errado", "Autor", ["velho"])
    assert search_records([rec], "antigo") == [rec]
    rec.title = "Título Novo Corrigido"
    rec.tags = ["novo"]
    assert search_records([rec], "antigo") == []
    assert search_records([rec], "corrigido") == [rec]
    assert search_records(
        [rec], "", filters=SearchFilters(tags=("velho",))) == []
    assert search_records(
        [rec], "", filters=SearchFilters(tags=("novo",))) == [rec]


def test_cache_is_bounded_and_eviction_keeps_results(monkeypatch):
    monkeypatch.setattr(search_module, "MAX_CACHED_SEARCH_CHARS", 2_000)
    records = [record(f"Um título razoavelmente longo número {i} "
                      "sobre bibliotecas e arquivos",
                      f"Autor de Exemplo {i}",
                      ["história", "biblioteca", "ensaio"],
                      language="pt", format="pdf")
               for i in range(100)]
    for _ in range(3):
        assert len(search_records(records, "bibliotecas")) == 50
        assert search_module._PARTS_CACHE_CHARS <= 2_000
        assert len(search_module._PARTS_CACHE) < len(records)


def test_repeated_words_collapse_in_prepared_fields():
    rec = record("biblioteca " * 180, "ação " * 300,
                 ["etiqueta " * 20] * 64)
    parts = search_module._record_parts(rec)
    # Distinct words only: thousands of repetitions prepare to a
    # handful of characters, so matching never rescans them.
    assert sum(len(text) for _, text in parts.fields) < 100
    assert parts.chars < 400
    assert search_records([rec], "biblioteca acao etiqueta") == [rec]
