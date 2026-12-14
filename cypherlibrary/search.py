"""Local search over the replicated catalog.

There is no search server. Every node holds a copy of the catalog
records it has accepted, and search runs over that local copy — so
search works offline, and no one can quietly remove a work from
everyone's results. The trade-off is honest: you only find what your
node (or the nodes it syncs with) has seen.

Besides free-text tokens, a search may carry facet filters
(:class:`SearchFilters`): language, format, tag, author, year range,
curator key, and whether this shelf holds the work. Filters are
exact where the metadata is exact (language/format/curator) and
accent-insensitive where a person types words (tag, author). They
narrow the records the query ranks; with no query tokens at all,
filters alone browse the matching slice of the catalog, so "every
Portuguese PDF from before 1930 that I hold" is one search. Every
filtered field is curator-asserted metadata, so a filter finds what
curators claimed, not what the bytes prove — the curator key is the
exception, since it is the signature's own key.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .catalog import CatalogRecord

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_HEX = re.compile(r"[0-9a-f]+")
# A curator filter shorter than this matches too many keys to mean
# "this curator"; the CLI and reader show the full key, so a prefix
# is only a typing shortcut.
MIN_CURATOR_PREFIX = 8
MAX_FILTER_VALUES = 32
MAX_FILTER_LENGTH = 200


def _fold(text: str) -> str:
    """Lowercase and strip accents, so 'biblioteca' finds 'Biblioteca'
    and 'acao' finds 'ação'."""
    if text.isascii():
        # Exact fast path: NFKD leaves ASCII unchanged and ASCII has
        # no combining marks, so folding it is just lowercasing.
        # Full-text search folds word by word over millions of words;
        # most of them take this path.
        return text.lower()
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(_fold(text))


def _clean_values(values: list[str] | tuple[str, ...], label: str) -> tuple[str, ...]:
    cleaned = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError(f"{label} filter values must be text")
        value = value.strip()
        if not value:
            raise ValueError(f"{label} filter value must not be empty")
        if len(value) > MAX_FILTER_LENGTH:
            raise ValueError(f"{label} filter value is too long")
        if value not in cleaned:
            cleaned.append(value)
    if len(cleaned) > MAX_FILTER_VALUES:
        raise ValueError(f"too many {label} filter values")
    return tuple(cleaned)


@dataclass(frozen=True)
class SearchFilters:
    """Facet filters narrowing a catalog search.

    Within one facet, any listed value matches (Portuguese *or*
    Spanish); across facets, every facet must match (Portuguese
    *and* PDF). ``held_work_ids`` is supplied by the node, never by
    the person searching: ``held_only`` keeps only works whose chunks
    this shelf actually holds. Construction validates eagerly, so a
    malformed filter is an error the caller reports, never a silent
    empty result that looks like "the library has nothing".
    """

    languages: tuple[str, ...] = ()
    formats: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    author: str = ""
    year_from: int | None = None
    year_to: int | None = None
    curator: str = ""
    held_only: bool = False
    held_work_ids: frozenset[str] = field(default=frozenset(), repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "languages",
                           tuple(v.lower() for v in
                                 _clean_values(self.languages, "language")))
        object.__setattr__(self, "formats",
                           tuple(v.lower().lstrip(".") for v in
                                 _clean_values(self.formats, "format")))
        object.__setattr__(self, "tags",
                           _clean_values(self.tags, "tag"))
        author = self.author.strip() if isinstance(self.author, str) else None
        if author is None or len(author) > MAX_FILTER_LENGTH:
            raise ValueError("author filter must be short text")
        object.__setattr__(self, "author", author)
        for label, year in (("year_from", self.year_from),
                            ("year_to", self.year_to)):
            if year is not None and (isinstance(year, bool)
                                     or not isinstance(year, int)
                                     or not -10000 <= year <= 10000):
                raise ValueError(f"{label} must be a year")
        if (self.year_from is not None and self.year_to is not None
                and self.year_from > self.year_to):
            raise ValueError("year range is backwards: "
                             "year_from is after year_to")
        curator = self.curator.strip().lower() \
            if isinstance(self.curator, str) else None
        if curator is None or (curator and (
                len(curator) < MIN_CURATOR_PREFIX or len(curator) > 64
                or not _HEX.fullmatch(curator))):
            raise ValueError(
                "curator filter must be a curator public key or its "
                f"first {MIN_CURATOR_PREFIX}+ hex characters")
        object.__setattr__(self, "curator", curator)

    @property
    def active(self) -> bool:
        return bool(self.languages or self.formats or self.tags
                    or self.author or self.year_from is not None
                    or self.year_to is not None or self.curator
                    or self.held_only)

    def matches(self, record: CatalogRecord) -> bool:
        if self.languages and record.language.strip().lower() \
                not in self.languages:
            return False
        if self.formats and record.format.strip().lower().lstrip(".") \
                not in self.formats:
            return False
        if self.tags:
            wanted = {_fold(tag) for tag in self.tags}
            if not wanted & {_fold(tag) for tag in record.tags}:
                return False
        if self.author:
            author_tokens = _tokens(record.author)
            if not all(any(token in word for word in author_tokens)
                       for token in _tokens(self.author)):
                return False
        if self.year_from is not None or self.year_to is not None:
            # A record with no stated year is not inside any range:
            # guessing a year for it would invent metadata.
            if record.year is None:
                return False
            if self.year_from is not None and record.year < self.year_from:
                return False
            if self.year_to is not None and record.year > self.year_to:
                return False
        if self.curator and not record.curator.lower().startswith(
                self.curator):
            return False
        if self.held_only and record.work_id not in self.held_work_ids:
            return False
        return True


def search_records(
    records: list[CatalogRecord],
    query: str,
    limit: int = 50,
    filters: SearchFilters | None = None,
) -> list[CatalogRecord]:
    """Rank records matching every query token and every filter.

    Title matches weigh most, then author, then tags, then the rest of
    the metadata (language, format, edition, ISBN, DOI, year). A token
    matches a field if it appears inside one of the field's words.
    With no query tokens, active filters browse their slice in title
    order; with neither, the result is empty rather than the whole
    catalog.
    """
    if limit <= 0:
        return []
    query_tokens = _tokens(query)
    if not query_tokens and not (filters and filters.active):
        return []
    scored: list[tuple[int, str, CatalogRecord]] = []
    for record in records:
        if filters is not None and not filters.matches(record):
            continue
        if not query_tokens:
            scored.append((0, record.title.lower(), record))
            continue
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
