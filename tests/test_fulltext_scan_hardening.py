"""Full-text scan bounds: the budget binds inside one work, and
matching does not fold every word in Python.

Reproduced before the fix: a 32 MiB TXT of small repeated words —
inside the 64 MiB per-work cap, past the 20M-character scan budget
and the index cap, so never cached — cost ~23 seconds on every
full-text search, because the budget was only checked between
works and every word was folded one by one.
"""

import re
import time

from cypherlibrary import Identity, Node
from cypherlibrary.fulltext import (
    MAX_TOTAL_TEXT_CHARS,
    match_segments,
    truncate_segments,
)
from cypherlibrary.search import _fold, _tokens

_WORD = re.compile(r"\S+")


def naive_match(segments, query):
    """The pre-fix algorithm, as the differential reference."""
    query_tokens = _tokens(query)[:16]
    if not query_tokens:
        return None
    found, occurrences, first = set(), 0, None
    for location, text in segments:
        for word in _WORD.finditer(text):
            matched = [t for t in query_tokens if t in _fold(word.group())]
            if matched:
                occurrences += 1
                found.update(matched)
                if first is None:
                    first = (location, text, word.start(), word.end())
    if len(found) < len(set(query_tokens)) or first is None:
        return None
    return first[0], occurrences


def test_match_agrees_with_naive_scan():
    segments = [
        ("Capítulo Um", "A biblioteca não tem dono. Biblioteca livre, "
                        "AÇÃO e coração; biblioteca-biblioteca."),
        ("Capítulo Dois", "Só farol e maré. " * 50 + "biblioteca"),
        ("", "palavra\xa0separada por espaço duro e\ttabulação\nnova linha"),
        ("Grego", "Ο Σίσυφος e o λόγος grego"),
    ]
    for query in ("biblioteca", "biblioteca nao", "acao coracao",
                  "farol mare", "separada tabulação", "λόγος",
                  "biblioteca inexistente", ""):
        expected = naive_match(segments, query)
        result = match_segments(segments, query)
        if expected is None:
            assert result is None, query
        else:
            assert result is not None, query
            assert result[1] == expected[0], query
            assert result[2] == expected[1], query


def test_match_across_chunk_boundaries_and_huge_word():
    # A match just past a chunk boundary, and one inside a single
    # word longer than a chunk: neither may be split or missed.
    text = "a " * 600_000 + "biblioteca " + "b" * 1_500_000 + "farol"
    result = match_segments([("", text)], "biblioteca farol")
    assert result is not None
    assert result[2] == 2
    assert "biblioteca" in result[0]


def test_repeated_small_words_match_fast():
    text = "a " * 8_000_000  # 16M characters, inside the scan budget
    start = time.monotonic()
    assert match_segments([("", text)], "biblioteca") is None
    # The per-word fold took ~12s here; chunked counting is C-speed.
    assert time.monotonic() - start < 3.0


def test_truncate_segments_cuts_to_budget():
    segments = [("um", "12345"), ("dois", "67890"), ("três", "abc")]
    kept, cut = truncate_segments(segments, 7)
    assert cut and kept == [("um", "12345"), ("dois", "67")]
    kept, cut = truncate_segments(segments, 13)
    assert not cut and kept == segments
    kept, cut = truncate_segments(segments, 0)
    assert cut and kept == []


def test_scan_budget_binds_inside_one_oversized_txt():
    node, curator = Node(name="ft"), Identity.generate()
    # One TXT past the whole scan budget: the token at the end is
    # beyond the searched part, the token at the start is inside it,
    # and both searches must say the scan stopped early instead of
    # silently searching (or silently missing) the whole work.
    data = (b"palavra " + b"a " * (MAX_TOTAL_TEXT_CHARS // 2)
            + b"alvo")
    node.add_work(data, curator, title="Grande", author="Autora",
                  language="pt", license="Public domain", format="txt")
    report = node.search_full_text("alvo")
    assert report.hits == []
    assert report.truncated
    report = node.search_full_text("palavra")
    assert [h.record.title for h in report.hits] == ["Grande"]
    assert report.truncated
