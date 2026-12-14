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
import threading
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import NamedTuple

from .catalog import CatalogRecord

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_HEX = re.compile(r"[0-9a-f]+")
# A curator filter shorter than this matches too many keys to mean
# "this curator"; the CLI and reader show the full key, so a prefix
# is only a typing shortcut.
MIN_CURATOR_PREFIX = 8
MAX_FILTER_VALUES = 32
MAX_FILTER_LENGTH = 200
# Bounds for the in-memory catalog-search cache below. A sync may
# carry 100,000 records, so the entry bound covers a whole synced
# catalog of ordinary records; the character bound is what actually
# caps memory when records carry near-maximum fields (a 2,000-char
# title and author plus 64 tags of 200 chars each). Past either
# bound the least recently used entries are evicted and simply
# re-tokenized on their next search.
MAX_CACHED_SEARCH_RECORDS = 131_072
MAX_CACHED_SEARCH_CHARS = 32_000_000

_COMBINING_TABLE: dict[int, None] | None = None
_ASTRAL = re.compile(r"[^\u0000-\uffff]")


def _combining_table() -> dict[int, None]:
    """Translation table deleting every BMP combining mark, built
    once on first use so importing this module stays cheap."""
    global _COMBINING_TABLE
    table = _COMBINING_TABLE
    if table is None:
        table = {code: None for code in range(0x10000)
                 if unicodedata.combining(chr(code))}
        _COMBINING_TABLE = table
    return table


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
    # Deleting combining marks through a translation table is the
    # same filter as checking unicodedata.combining per character,
    # at C speed: catalog fields are untrusted and may carry
    # thousands of accented characters per record, and a per-
    # character Python loop made one search over a few hundred
    # near-maximum records cost most of a second, every time.
    folded = decomposed.translate(_combining_table())
    if _ASTRAL.search(folded):
        # Combining marks above the BMP are not in the table; they
        # are rare enough to filter the slow way when present.
        folded = "".join(c for c in folded
                         if not unicodedata.combining(c))
    return folded


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(_fold(text))


class _RecordParts(NamedTuple):
    """One record prepared for searching: each weighted field as its
    distinct folded words joined by spaces, and the folded tag set.
    A query token contains
    no space, so ``token in joined`` is true exactly when the token
    appears inside one of the field's words — the same match the
    word-by-word scan made, answered by one substring search."""

    fields: tuple[tuple[int, str], ...]
    folded_tags: frozenset[str]
    chars: int


def _joined(words: list[str]) -> str:
    # Distinct words only: a repeated word cannot change whether a
    # token matches, and a hostile record repeating one word
    # thousands of times must not make every search scan them all.
    return " ".join(dict.fromkeys(words))


def _build_parts(record: CatalogRecord) -> _RecordParts:
    fields = (
        (5, _joined(_tokens(record.title))),
        (3, _joined(_tokens(record.author))),
        (2, _joined([t for tag in record.tags for t in _tokens(tag)])),
        (1, _joined(_tokens(" ".join([
            record.language, record.format, record.edition,
            record.isbn, record.doi, str(record.year or ""),
        ])))),
    )
    folded_tags = frozenset(_fold(tag) for tag in record.tags)
    chars = (sum(len(text) for _, text in fields)
             + sum(len(tag) for tag in folded_tags))
    return _RecordParts(fields, folded_tags, chars)


# Prepared records, keyed by the exact field values they were built
# from, so a mutated or corrected record can never be searched as
# its earlier self. The key holds references to the record's own
# strings (whose hashes Python caches), not copies. Derived data
# only: never persisted, synced, or trusted for anything but speed.
_PARTS_CACHE: OrderedDict[tuple, _RecordParts] = OrderedDict()
_PARTS_CACHE_CHARS = 0
_PARTS_CACHE_LOCK = threading.Lock()


def _record_parts(record: CatalogRecord) -> _RecordParts:
    global _PARTS_CACHE_CHARS
    try:
        key = (record.title, record.author, tuple(record.tags),
               record.language, record.format, record.edition,
               record.isbn, record.doi, record.year)
        hash(key)
    except TypeError:
        # Unhashable field values (a record that never passed
        # validation): prepare it directly, cache nothing.
        return _build_parts(record)
    with _PARTS_CACHE_LOCK:
        parts = _PARTS_CACHE.get(key)
        if parts is not None:
            _PARTS_CACHE.move_to_end(key)
            return parts
    parts = _build_parts(record)
    if parts.chars > MAX_CACHED_SEARCH_CHARS:
        return parts
    with _PARTS_CACHE_LOCK:
        existing = _PARTS_CACHE.get(key)
        if existing is not None:
            _PARTS_CACHE.move_to_end(key)
            return existing
        _PARTS_CACHE[key] = parts
        _PARTS_CACHE_CHARS += parts.chars
        while (len(_PARTS_CACHE) > MAX_CACHED_SEARCH_RECORDS
               or _PARTS_CACHE_CHARS > MAX_CACHED_SEARCH_CHARS):
            _, evicted = _PARTS_CACHE.popitem(last=False)
            _PARTS_CACHE_CHARS -= evicted.chars
    return parts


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
        # Folded once here, not once per record examined: matches()
        # runs over the whole catalog, and rebuilding the wanted-tag
        # set and re-tokenizing the author filter for every record
        # made a filtered search pay that work catalog-size times.
        object.__setattr__(self, "_folded_tags",
                           frozenset(_fold(tag) for tag in self.tags))
        object.__setattr__(self, "_author_tokens",
                           tuple(_tokens(self.author)))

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
            if not self._folded_tags & _record_parts(record).folded_tags:
                return False
        if self.author:
            # fields[1] is the author field's joined distinct words;
            # a token has no space, so substring search over the
            # joined text matches inside a word exactly as before.
            author_text = _record_parts(record).fields[1][1]
            if not all(token in author_text
                       for token in self._author_tokens):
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
        # Prepared once per distinct record content and cached
        # (bounded, see _record_parts): re-folding and
        # re-tokenizing every title, author, and tag on every
        # search made a large catalog cost seconds per query in
        # the reader, repeatably, with nothing learned between
        # searches.
        parts = _record_parts(record)
        score = 0
        matched_all = True
        for token in query_tokens:
            best = 0
            for weight, text in parts.fields:
                if weight > best and token in text:
                    best = weight
            if best == 0:
                matched_all = False
                break
            score += best
        if matched_all:
            scored.append((score, record.title.lower(), record))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [record for _, _, record in scored[:limit]]
