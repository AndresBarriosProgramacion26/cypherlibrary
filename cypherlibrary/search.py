"""Local search over the replicated catalog.

There is no search server. Every node holds a copy of the catalog
records it has accepted, and search runs over that local copy — so
search works offline, and no one can quietly remove a work from
everyone's results. The trade-off is honest: you only find what your
node (or the nodes it syncs with) has seen.
"""

from __future__ import annotations

import re
import unicodedata

from .catalog import CatalogRecord

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


def _fold(text: str) -> str:
    """Lowercase and strip accents, so 'biblioteca' finds 'Biblioteca'
    and 'acao' finds 'ação'."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(_fold(text))


def search_records(records: list[CatalogRecord], query: str, limit: int = 50) -> list[CatalogRecord]:
    """Rank records matching every query token.

    Title matches weigh most, then author, then tags, then the rest of
    the metadata (language, format, edition, ISBN, DOI, year). A token
    matches a field if it appears inside one of the field's words.
    """
    query_tokens = _tokens(query)
    if not query_tokens:
        return []
    scored: list[tuple[int, str, CatalogRecord]] = []
    for record in records:
        fields = [
            (5, _tokens(record.title)),
            (3, _tokens(record.author)),
            (2, [t for tag in record.tags for t in _tokens(tag)]),
            (1, _tokens(" ".join([
                record.language, record.format, record.edition,
                record.isbn, record.doi, str(record.year or ""),
            ]))),
        ]
        score = 0
        matched_all = True
        for token in query_tokens:
            best = 0
            for weight, words in fields:
                if any(token in word for word in words):
                    best = max(best, weight)
            if best == 0:
                matched_all = False
                break
            score += best
        if matched_all:
            scored.append((score, record.title.lower(), record))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [record for _, _, record in scored[:limit]]
