"""A curated list of public-domain classics for the starter commons.

The commons tooling can package, verify, and adopt a curated
collection, and ``commons seed`` pins a few short works written for
CypherLibrary (LIV) itself — but the starter commons still lacked
the thing a library is for: great books a volunteer can recognize.
This module is the curation step that was missing. It names a
small, deliberate shelf of classics, says why each one is on the
list, and states the rights basis for each: every author here died
in or before 1955, so even a life-plus-70-years copyright term has
expired everywhere that term applies.

Honest limits, stated plainly: no text is bundled and nothing is
fetched by this module. What it now also carries is one curated
public-domain source copy per classic (five for the five tomes of
Les Misérables), as a ready ``fetch-list`` document
(``classics_fetch_list``, shipped as ``classics-fetch-list.json``):
the operator reviews the list, fetches with ``fetch-list --apply``,
checks the edition in hand, and signs with
``commons classics --publish``. A modern translation, a modern
editor's notes and apparatus, or a modern typesetting can still be
under copyright even when the underlying work is not, so each
source states its edition or translation and its rights basis in
the record's license and provenance, so the next volunteer can
check the claim instead of trusting it. The two Russian classics
are sourced in named public-domain English translations, stated
as such; every other source is the original language. Every
source carries the sha256 and size of the exact copy that was
fetched, checked against its stated edition, and shelved on
2026-12-16 (13 of 13 classics, 17 works, replicated to a second
shelf that served a work hash-identically after the origin was
switched off), so a later fetch refuses different bytes instead
of silently signing whatever the address serves that day. A
source that legitimately re-issues its file will fail the pin
until a curator re-checks the new copy and updates it.

The list mixes Portuguese-language classics with world literature
in its original languages. It is a starting shelf, not a canon:
curators are expected to argue with it and publish their own
collections; that argument, signed and replicated, is the point of
the software.

``publish_classics`` is the step from list to shelf: it takes the
classics whose bytes this shelf actually holds (matched by stated
title and author, as in ``check_classics``), one edition per
classic — one per volume for a multi-volume classic — and signs
them as a followable collection under the operator's curator
key. Publishing asserts the operator checked the edition in
hand; the signature proves the curator's claim, never that the
bytes are the classic.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Life plus 70 years is the longest common copyright term for a
# named author. An author who died in or before this year is out
# of copyright under that term in 2026, with margin to spare.
MAX_AUTHOR_DEATH_YEAR = 1955

LANGUAGE_NAMES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "pt": "Portuguese",
    "ru": "Russian",
}


def _rights_basis(author_death_year: int) -> str:
    return (
        f"Author died in {author_death_year}; a life-plus-70-years "
        "copyright term has expired, so the original text is in "
        "the public domain. A modern translation or edition may "
        "still be copyrighted: use the original text or a "
        "public-domain translation, and check the copy in hand."
    )


@dataclass(frozen=True)
class ClassicEntry:
    """One curated classic: what it is, why it is here, and why
    its original text may be copied freely."""

    title: str
    author: str
    author_death_year: int
    first_published_year: int
    language: str  # original language, as a short code
    rights_basis: str
    curation_note: str
    volumes: int = 1  # >1 when the work is shelved volume by volume

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "author": self.author,
            "author_death_year": self.author_death_year,
            "first_published_year": self.first_published_year,
            "language": self.language,
            "rights_basis": self.rights_basis,
            "curation_note": self.curation_note,
        }


def _entry(title, author, death, published, language, note,
           volumes=1):
    return ClassicEntry(
        title=title,
        author=author,
        author_death_year=death,
        first_published_year=published,
        language=language,
        rights_basis=_rights_basis(death),
        curation_note=note,
        volumes=volumes,
    )


CLASSICS: tuple[ClassicEntry, ...] = (
    _entry(
        "Dom Casmurro", "Machado de Assis", 1908, 1899, "pt",
        "The great Brazilian novel of jealousy and unreliable "
        "memory; short, rereadable, and the first book many "
        "Portuguese-language readers would look for on the shelf.",
    ),
    _entry(
        "Iracema", "José de Alencar", 1877, 1865, "pt",
        "A founding romance of Brazilian literature, written in "
        "a deliberately Brazilian Portuguese; the starter shelf "
        "should show the language being made, not only used.",
    ),
    _entry(
        "Os Sertões", "Euclides da Cunha", 1909, 1902, "pt",
        "Part reportage, part epic, on the Canudos war and the "
        "Brazilian backlands; proof the commons is for documents "
        "and history, not only novels.",
    ),
    _entry(
        "Triste Fim de Policarpo Quaresma", "Lima Barreto",
        1922, 1915, "pt",
        "A satire of patriotism and bureaucracy that still reads "
        "as current affairs; keeps the Portuguese shelf honest "
        "about power, not only lyrical about landscape.",
    ),
    _entry(
        "Os Maias", "Eça de Queirós", 1900, 1888, "pt",
        "The Portuguese realist novel at its sharpest, included "
        "so the Portuguese-language shelf spans both sides of "
        "the Atlantic.",
    ),
    _entry(
        "Don Quijote de la Mancha", "Miguel de Cervantes",
        1616, 1605, "es",
        "The first modern novel and still the funniest argument "
        "for keeping books: a reader remade by what he read, "
        "preserved by copies for four centuries.",
    ),
    _entry(
        "Hamlet", "William Shakespeare", 1616, 1603, "en",
        "The most quoted play in English; a shelf without it "
        "would have to explain itself, and short works replicate "
        "cheaply on small shelves.",
    ),
    _entry(
        "Pride and Prejudice", "Jane Austen", 1817, 1813, "en",
        "Comedy of manners with a steel core; among the most "
        "reread novels in any language and a gentle first pin "
        "for a new reader.",
    ),
    _entry(
        "Frankenstein; or, The Modern Prometheus", "Mary Shelley",
        1851, 1818, "en",
        "Science fiction begins here, written by a teenager; "
        "also a standing warning to creators about abandoning "
        "what they made — a fair motto for a library.",
    ),
    _entry(
        "Les Misérables", "Victor Hugo", 1885, 1862, "fr",
        "The novel of the outcast and the law, vast and humane; "
        "included in the original French so the shelf is not "
        "only translations of other people's classics.",
        volumes=5,
    ),
    _entry(
        "Crime and Punishment", "Fyodor Dostoevsky", 1881, 1866,
        "ru",
        "A murderer argues with his own conscience for six "
        "hundred pages; the psychological novel's founding "
        "document.",
    ),
    _entry(
        "War and Peace", "Leo Tolstoy", 1910, 1869, "ru",
        "The long shelf anchor: history, family, and war at a "
        "scale that tests chunking, replication, and a reader's "
        "winter alike.",
    ),
    _entry(
        "Adventures of Huckleberry Finn", "Mark Twain", 1910,
        1884, "en",
        "A boy, a raft, and a country arguing with itself about "
        "freedom; the American classic most often challenged "
        "and most worth keeping in circulation.",
    ),
)



@dataclass(frozen=True)
class ClassicSource:
    """One curated public-domain source copy of one classic.

    ``classic_title`` names the list entry this copy shelves;
    ``title`` is the record title the fetched copy is signed
    under (a volume title for a multi-volume classic). The
    edition, license, and provenance state exactly which copy
    this is and why it may be copied, so the operator checks a
    named edition instead of trusting a bare address."""

    classic_title: str
    title: str
    author: str
    year: int
    language: str
    edition: str
    license: str
    provenance: str
    url: str
    format: str
    sha256: str = ""
    size: int = 0

    def to_fetch_entry(self) -> dict:
        return {
            "url": self.url,
            "title": self.title,
            "author": self.author,
            "year": self.year,
            "language": self.language,
            "edition": self.edition,
            "license": self.license,
            "provenance": self.provenance,
            "tags": ["classic", "public-domain",
                     "starter-commons"],
            "format": self.format,
            "sha256": self.sha256,
            "size": self.size,
        }


def _source_license(death_year: int) -> str:
    return (
        "Public domain: the author died in "
        f"{death_year}, so a life-plus-70-years term has "
        "expired, and the source catalog states this copy is "
        "public domain in the USA. The operator checks the "
        "edition in hand before signing.")


def _epub_source(classic, title, author, year, language,
                 edition, license_text, ebook_no, sha256, size):
    url = (f"https://www.gutenberg.org/cache/epub/{ebook_no}"
           f"/pg{ebook_no}.epub")
    return ClassicSource(
        classic_title=classic, title=title, author=author,
        year=year, language=language, edition=edition,
        license=license_text,
        provenance=(
            "Curated public-domain source copy, source eBook "
            f"#{ebook_no} (catalog page "
            f"https://www.gutenberg.org/ebooks/{ebook_no}); "
            "fetched from the stated address and checked by "
            "the operator before signing."),
        url=url, format="epub", sha256=sha256, size=size)


# One source copy per classic, in classics-list order, except
# Les Misérables, whose French text is shelved as its five
# tomes. Every address was checked against its source catalog
# page on 2026-12-16: title, author, language, and the
# catalog's public-domain statement; then every copy was
# fetched, its own stated title/author/rights (the 1905 title
# page for Os Sertões) checked against the entry, and the
# sha256/size below pinned from those exact bytes.
CLASSIC_SOURCES: tuple[ClassicSource, ...] = (
    _epub_source(
        "Dom Casmurro", "Dom Casmurro", "Machado de Assis",
        1899, "pt",
        "Original Portuguese text, source eBook #55752",
        _source_license(1908), 55752, "f829e8a0f8bae2d3072929c8c337d7771a919ab3756521e717d82e510fe82b48", 227279),
    _epub_source(
        "Iracema", "Iracema", "José de Alencar", 1865, "pt",
        "Original Portuguese text (1890 edition with a "
        "biographical notice), source eBook #67740",
        _source_license(1877), 67740, "85e31def78c9fabcae19ea56f1cfd6969a70c1145e5eea45927a41d027bbb8de", 153682),
    ClassicSource(
        classic_title="Os Sertões", title="Os Sertões",
        author="Euclides da Cunha", year=1902, language="pt",
        edition="Original Portuguese text, third corrected "
                "edition scan (1905)",
        license=_source_license(1909),
        provenance=(
            "Curated public-domain source copy: a mechanical "
            "scan of the 1905 third edition, stated public "
            "domain in Brazil and the USA on its file page "
            "https://commons.wikimedia.org/wiki/"
            "File:Os_sert%C3%B5es_1905.pdf; fetched from the "
            "stated address and checked by the operator "
            "before signing."),
        url=("https://commons.wikimedia.org/wiki/"
             "Special:FilePath/Os_sert%C3%B5es_1905.pdf"),
        format="pdf", sha256="1d9161bd687b5c57464a8f1f68bd9d74260ea4797f1fb93afd5260edb33099e3", size=16078088),
    _epub_source(
        "Triste Fim de Policarpo Quaresma",
        "Triste Fim de Policarpo Quaresma", "Lima Barreto",
        1915, "pt",
        "Original Portuguese text (1915 edition, old "
        "spelling 'Polycarpo' on its title page), source "
        "eBook #67535",
        _source_license(1922), 67535, "15ab0aba93bbedcb45d1128becd3c9fc8419b8e9efaa0909bd23fa40cac785f0", 255261),
    _epub_source(
        "Os Maias", "Os Maias", "Eça de Queirós", 1888, "pt",
        "Original Portuguese text ('episodios da vida "
        "romantica', both volumes in one file), source "
        "eBook #40409",
        _source_license(1900), 40409, "2ce710fe2255186a9b8c1fcb944b234a972d66a0baf4cb89f6b52c92ac01f450", 691272),
    _epub_source(
        "Don Quijote de la Mancha",
        "Don Quijote de la Mancha", "Miguel de Cervantes",
        1605, "es",
        "Original Spanish text (both parts; source title "
        "'Don Quijote'), source eBook #2000",
        _source_license(1616), 2000, "0609e0b6ca462bfcf7d0c3798f67e542664198c10b403ed3764fb0ba8213c8b9", 983401),
    _epub_source(
        "Hamlet", "Hamlet", "William Shakespeare", 1603,
        "en", "Original English text, source eBook #1524",
        _source_license(1616), 1524, "d792610dc371e61f6b4514565a958bc96d417a0ca3dd896dd87b01e2fbe58d99", 214077),
    _epub_source(
        "Pride and Prejudice", "Pride and Prejudice",
        "Jane Austen", 1813, "en",
        "Original English text, source eBook #1342",
        _source_license(1817), 1342, "cb0d439ee71c4a14f18249759ad5bf1f753b201a298ccb0b10b53536bf5818b6", 609131),
    _epub_source(
        "Frankenstein; or, The Modern Prometheus",
        "Frankenstein; or, The Modern Prometheus",
        "Mary Shelley", 1818, "en",
        "Original English text, source eBook #84",
        _source_license(1851), 84, "4af39abf2fce568360b493c01d3d1a1be8cdf01ab2d819cac58c32b9320af4d6", 294205),
    _epub_source(
        "Les Misérables", "Les Misérables Tome I: Fantine",
        "Victor Hugo", 1862, "fr",
        "Original French text, Tome I of five, source "
        "eBook #17489",
        _source_license(1885), 17489, "72d637f17434491184c483d8f426d787a2eea82f4697946a6bacc964443e3666", 362791),
    _epub_source(
        "Les Misérables", "Les Misérables Tome II: Cosette",
        "Victor Hugo", 1862, "fr",
        "Original French text, Tome II of five, source "
        "eBook #17493",
        _source_license(1885), 17493, "937b99bc39be3b4da6af37046eca7877293e3486488b996e933c9dfeb664af86", 329549),
    _epub_source(
        "Les Misérables", "Les Misérables Tome III: Marius",
        "Victor Hugo", 1862, "fr",
        "Original French text, Tome III of five, source "
        "eBook #17494",
        _source_license(1885), 17494, "fe1e74a7e559c2341de80b947d1e02076276ee31c058c26ce92a4ea4dafb8a92", 295816),
    _epub_source(
        "Les Misérables",
        "Les Misérables Tome IV: L'idylle rue Plumet et "
        "l'épopée rue Saint-Denis",
        "Victor Hugo", 1862, "fr",
        "Original French text, Tome IV of five, source "
        "eBook #17518",
        _source_license(1885), 17518, "e60bda3a603a4a5973614374ff47721cc89b0a901a930ae1c062262ffb1d8945", 397343),
    _epub_source(
        "Les Misérables",
        "Les Misérables Tome V: Jean Valjean",
        "Victor Hugo", 1862, "fr",
        "Original French text, Tome V of five, source "
        "eBook #17519",
        _source_license(1885), 17519, "a1ad1d652d88a1da3d59354c592cb17095b86b00e9e25f94635baa8158af13a8", 349750),
    _epub_source(
        "Crime and Punishment", "Crime and Punishment",
        "Fyodor Dostoevsky", 1866, "en",
        "English translation by Constance Garnett (1914), "
        "itself in the public domain; not the Russian "
        "original, source eBook #2554",
        "Public domain: the author died in 1881 and this "
        "named English translation is itself in the public "
        "domain; the source catalog states this copy is "
        "public domain in the USA. A modern translation "
        "would not be: the operator checks the edition in "
        "hand before signing.", 2554, "1cde50fdc6b23cb0733380078d2a0f9fd01d62126284dcdd90fdc21d2bf5c1b0", 627089),
    _epub_source(
        "War and Peace", "War and Peace", "Leo Tolstoy",
        1869, "en",
        "English translation by Louise and Aylmer Maude "
        "(1922-1923), itself in the public domain; not "
        "the Russian original, source eBook #2600",
        "Public domain: the author died in 1910 and this "
        "named English translation is itself in the public "
        "domain; the source catalog states this copy is "
        "public domain in the USA. A modern translation "
        "would not be: the operator checks the edition in "
        "hand before signing.", 2600, "5d361cf994b5846958aed0f0ee3edcaa732dfc26670a483545b8129aceadc19e", 1802784),
    _epub_source(
        "Adventures of Huckleberry Finn",
        "Adventures of Huckleberry Finn", "Mark Twain",
        1884, "en",
        "Original English text, source eBook #76",
        _source_license(1910), 76, "86dfe26d0b6e3adff51ead29456157e7b4a552d0129314fd1195c03b499008ef", 347233),
)

FETCH_LIST_FORMAT = "cypherlibrary-fetch-list/1"


def classics_fetch_list(
        sources: tuple[ClassicSource, ...] = CLASSIC_SOURCES
        ) -> dict:
    """The curated sources as a fetch-list document.

    The operator reviews it, fetches every classic onto the
    shelf with ``fetch-list classics-fetch-list.json --apply``
    (the shipped file is this document), checks the editions
    in hand, and signs them with ``commons classics
    --publish``. Fetching dials the stated addresses only on
    ``--apply``; planning dials and signs nothing."""
    return {
        "format": FETCH_LIST_FORMAT,
        "works": [source.to_fetch_entry() for source in sources],
    }


def validate_classic_sources(
        entries: tuple[ClassicEntry, ...] = CLASSICS,
        sources: tuple[ClassicSource, ...] = CLASSIC_SOURCES
        ) -> list[str]:
    """Check the sources keep the curation's word.

    Every classic has exactly one source copy per volume, in
    list order; every address is HTTPS with no credentials,
    fragment, or query; title, author, edition, license, and
    provenance are stated; the copy's language is the
    original unless the edition names a public-domain
    translation; and no two sources share an address or a
    record title. Empty means the list is shelf-ready."""
    problems: list[str] = []
    by_classic: dict[str, list[ClassicSource]] = {}
    for source in sources:
        by_classic.setdefault(source.classic_title,
                              []).append(source)
    expected_titles = [entry.title for entry in entries]
    seen_order: list[str] = []
    for source in sources:
        if not seen_order or seen_order[-1] != source.classic_title:
            seen_order.append(source.classic_title)
    if seen_order != expected_titles:
        problems.append(
            "sources are not grouped in classics-list order "
            f"covering every classic: {seen_order}")
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    for entry in entries:
        copies = by_classic.get(entry.title, [])
        if len(copies) != entry.volumes:
            problems.append(
                f"{entry.title!r}: {len(copies)} source "
                f"copies for {entry.volumes} volume(s)")
        for source in copies:
            label = f"{source.title!r} ({entry.title!r})"
            for field in ("title", "author", "edition",
                          "license", "provenance", "url",
                          "format"):
                if not getattr(source, field).strip():
                    problems.append(f"{label}: {field} is empty")
            if source.author != entry.author:
                problems.append(
                    f"{label}: author {source.author!r} is "
                    f"not the listed {entry.author!r}")
            if source.year != entry.first_published_year:
                problems.append(
                    f"{label}: year {source.year} is not the "
                    "first-publication year "
                    f"{entry.first_published_year}")
            if source.language != entry.language and                     "translation" not in source.edition.lower():
                problems.append(
                    f"{label}: language {source.language!r} "
                    "is not the original "
                    f"{entry.language!r} and the edition "
                    "does not name a translation")
            if len(source.sha256) != 64 or any(
                    ch not in "0123456789abcdef"
                    for ch in source.sha256):
                problems.append(
                    f"{label}: sha256 pin is not 64 hex "
                    "characters of a checked copy")
            if source.size <= 0:
                problems.append(
                    f"{label}: size pin is not positive")
            if "public domain" not in source.license.lower():
                problems.append(
                    f"{label}: license does not state the "
                    "public-domain basis")
            if not source.url.startswith("https://") or                     any(mark in source.url
                        for mark in ("@", "#", "?", " ")):
                problems.append(
                    f"{label}: address is not a plain HTTPS "
                    f"address: {source.url!r}")
            if source.format not in ("epub", "pdf", "txt",
                                     "md"):
                problems.append(
                    f"{label}: unsupported format "
                    f"{source.format!r}")
            if source.url in seen_urls:
                problems.append(
                    f"{label}: duplicate source address")
            seen_urls.add(source.url)
            folded = _fold(source.title)
            if folded in seen_titles:
                problems.append(
                    f"{label}: duplicate record title")
            seen_titles.add(folded)
    return problems


def classics_as_dicts(
        entries: tuple[ClassicEntry, ...] = CLASSICS) -> list[dict]:
    """The curated list as plain dictionaries, in shelf order."""
    return [entry.to_dict() for entry in entries]


def validate_classics(entries=CLASSICS) -> list[str]:
    """Check the invariants the curation promises.

    Returns a list of problems; empty means the list keeps its
    word. The checks are the ones a skeptical volunteer would
    make: no duplicates, every author long enough dead for a
    life-plus-70 term to have expired, a stated rights basis
    that names the death year and warns about translations and
    editions, sane years, a known original language, and no
    download addresses smuggled into any field — this list
    points at works, never at copies.
    """
    problems: list[str] = []
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        label = f"{entry.title!r} by {entry.author!r}"
        for field in ("title", "author", "language",
                      "rights_basis", "curation_note"):
            value = getattr(entry, field)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{label}: {field} is empty")
                continue
            lowered = value.lower()
            if "http://" in lowered or "https://" in lowered \
                    or "www." in lowered:
                problems.append(
                    f"{label}: {field} carries a download address; "
                    "the list names works, not copies")
        key = (entry.title.casefold().strip(),
               entry.author.casefold().strip())
        if key in seen:
            problems.append(f"{label}: duplicate title and author")
        seen.add(key)
        death = entry.author_death_year
        published = entry.first_published_year
        if not isinstance(death, int) or isinstance(death, bool):
            problems.append(f"{label}: author death year is not "
                            "a year")
            continue
        if death > MAX_AUTHOR_DEATH_YEAR:
            problems.append(
                f"{label}: author died in {death}, after "
                f"{MAX_AUTHOR_DEATH_YEAR}; a life-plus-70 term "
                "may not have expired")
        if not isinstance(published, int) \
                or isinstance(published, bool):
            problems.append(f"{label}: first published year is "
                            "not a year")
        elif not 1 <= published <= death + 50:
            problems.append(
                f"{label}: first published in {published} does "
                f"not sit sanely beside a death in {death}")
        if death < 1:
            problems.append(f"{label}: author death year is not "
                            "sane")
        if entry.language not in LANGUAGE_NAMES:
            problems.append(
                f"{label}: unknown original language "
                f"{entry.language!r}")
        if str(death) not in entry.rights_basis:
            problems.append(
                f"{label}: rights basis does not name the "
                "author's death year")
        if "translation" not in entry.rights_basis.lower():
            problems.append(
                f"{label}: rights basis does not warn that a "
                "modern translation or edition may still be "
                "copyrighted")
    if not entries:
        problems.append("the classics list is empty")
    return problems


def _fold(text: str) -> str:
    """Lowercase, strip accents, and collapse every run of
    non-alphanumeric characters to one space, so a catalog record
    stating 'OS SERTÕES' or 'Os Sertoes' matches the list entry
    'Os Sertões'. Catalog fields are untrusted claims; folding
    only decides whether two stated names are the same name."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    folded = "".join(c for c in decomposed
                     if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", folded).strip()


def _title_forms(title: str) -> set[str]:
    """The folded forms a record may state for one classic: the
    full title, and the part before a ';' subtitle separator, so
    a record titled 'Frankenstein' matches the list entry
    'Frankenstein; or, The Modern Prometheus'."""
    forms = {_fold(title)}
    head, separator, _tail = title.partition(";")
    if separator:
        forms.add(_fold(head))
    return {form for form in forms if form}


_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5,
          "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
_VOLUME_WORDS = {"tome", "volume", "vol", "part", "parte",
                 "livro", "book"}


def _volume_number(stated_title: str,
                   entry: ClassicEntry) -> int | None:
    """The volume a record title states for a multi-volume
    classic ('Les Misérables Tome III: Marius' is volume 3),
    or None when it states none. Only a volume word plus a
    number within the classic's volume count counts, directly
    after the classic's title — a sequel or a commentary that
    merely starts with the title does not match, and a
    single-volume classic never gains volumes this way."""
    if entry.volumes <= 1:
        return None
    folded = _fold(stated_title)
    for form in _title_forms(entry.title):
        if not folded.startswith(form + " "):
            continue
        rest = folded[len(form) + 1:].split(" ")
        if len(rest) < 2 or rest[0] not in _VOLUME_WORDS:
            continue
        number = _ROMAN.get(rest[1])
        if number is None and rest[1].isdigit():
            number = int(rest[1])
        if number is not None and 1 <= number <= entry.volumes:
            return number
    return None


def _authors_match(stated: str, listed: str) -> bool:
    """True when a record's stated author names the listed
    author: equal after folding, or one is the other with extra
    leading names ('Joaquim Maria Machado de Assis' for 'Machado
    de Assis'). An empty stated author matches nobody — a record
    that does not say who wrote the work cannot claim a place on
    the curated shelf by title alone."""
    stated_folded = _fold(stated)
    listed_folded = _fold(listed)
    if not stated_folded or not listed_folded:
        return False
    return (stated_folded == listed_folded
            or stated_folded.endswith(" " + listed_folded)
            or listed_folded.endswith(" " + stated_folded))


def check_classics(records, held_work_ids,
                   entries: tuple[ClassicEntry, ...] = CLASSICS
                   ) -> dict:
    """Compare the curated list against one shelf's catalog.

    ``records`` is an iterable of catalog records (objects with
    ``work_id``, ``title``, ``author``, and ``language``
    attributes); ``held_work_ids`` is the set of work IDs whose
    bytes this shelf actually holds. Each classic is reported
    as ``held`` (a matching record whose bytes are here),
    ``catalog-only`` (a matching record, bytes not here — sync
    or supply a copy), or ``missing`` (no matching record).

    Matching is by stated title and author, accent- and
    case-insensitively. That is an honest, bounded claim: it
    proves the shelf's catalog *says* it has the classic, not
    that the bytes are the classic, and a translation cataloged
    under a different title will not match — the matched
    records' stated titles and languages are reported so the
    operator can see exactly what matched and judge it.
    """
    held = set(held_work_ids)
    records = list(records)
    by_title: dict[str, list] = {}
    by_first_word: dict[str, list] = {}
    for record in records:
        folded = _fold(record.title)
        by_title.setdefault(folded, []).append(record)
        if folded:
            by_first_word.setdefault(
                folded.split(" ", 1)[0], []).append(record)
    checked = []
    counts = {"held": 0, "catalog-only": 0, "missing": 0}
    for entry in entries:
        matched = []
        seen_work_ids = set()
        candidates = []
        for form in _title_forms(entry.title):
            candidates.extend(by_title.get(form, []))
        if entry.volumes > 1:
            # Volume titles ('... Tome III: Marius') share the
            # classic title's first word; only they are scanned
            # beyond the exact-title index.
            first = _fold(entry.title).split(" ", 1)[0]
            candidates.extend(by_first_word.get(first, []))
        for record in candidates:
            if record.work_id in seen_work_ids:
                continue
            volume = _volume_number(record.title, entry)
            if _fold(record.title) not in _title_forms(entry.title) \
                    and volume is None:
                continue
            if not _authors_match(record.author, entry.author):
                continue
            seen_work_ids.add(record.work_id)
            matched.append({
                "work_id": record.work_id,
                "title": record.title,
                "author": record.author,
                "language": record.language,
                "held": record.work_id in held,
                "volume": volume,
            })
        matched.sort(key=lambda item: item["work_id"])
        if any(item["held"] for item in matched):
            status = "held"
        elif matched:
            status = "catalog-only"
        else:
            status = "missing"
        counts[status] += 1
        checked.append({
            "title": entry.title,
            "author": entry.author,
            "language": entry.language,
            "status": status,
            "matched": matched,
        })
    return {
        "classics": checked,
        "held": counts["held"],
        "catalog_only": counts["catalog-only"],
        "missing": counts["missing"],
        "total": len(entries),
        "note": "Matched by stated title and author, accents "
                "and case aside. A match proves the catalog "
                "says the classic is here, not that the bytes "
                "are the classic; a translation cataloged "
                "under another title does not match; a "
                "multi-volume classic also matches its stated "
                "volume titles. Supply "
                "missing copies with add, add-many, or a "
                "reviewed fetch-list, checking the edition "
                "in hand.",
    }


CLASSICS_COLLECTION_NAME = "CypherLibrary Classics"


def classics_collection_description(included: int,
                                    total: int = len(CLASSICS)) -> str:
    """The signed description: honest about partial coverage and
    about what public domain does not settle."""
    partial = (
        " This collection is partial until all of them are held."
        if included < total else "")
    return (
        "Curated public-domain classics held on this shelf: "
        f"{included} of {total} from the CypherLibrary classics "
        "list. The originals are in the public domain, but the "
        "edition or translation in hand must be checked — a "
        "modern translation or edition may still be copyrighted; "
        "each work's record states its license and provenance."
        + partial)


def _language_matches(stated: str, original: str) -> bool:
    """True when a record's stated language is the classic's
    original language, allowing a regional tag ('pt-BR' states
    Portuguese). An unstated language matches nothing."""
    stated = (stated or "").strip().lower()
    return bool(stated) and stated.split("-")[0] == original


def publish_classics(node, identity) -> dict:
    """Sign the classics this shelf holds as one collection.

    Only held matches are included, one edition per classic
    per volume, in classics-list and volume order: a held
    edition stating the original
    language is preferred, otherwise the smallest work ID wins
    deterministically; other held editions are reported as
    skipped, never silently dropped. Catalog-only and missing
    classics are counted and left out — a collection must not
    claim a shelf holds what it does not.

    Idempotent, like ``seed_starter``: an own current collection
    with this name listing exactly these works under exactly
    this description signs nothing ("already-current"); a
    different list signs the next version of the same series;
    no such collection publishes a new one. Included works are
    pinned and un-declined, because publishing is the operator
    saying this shelf keeps them.

    Refuses (ValueError, before signing or pinning anything)
    when no classic is held, when the operator's key is blocked,
    revoked, or rotated away on this shelf, or when their own
    classics collection is forked, duplicated across series, or
    renamed — publishing must not silently start a second series
    with the same name and call it the classics.
    """
    own_key = identity.public_key_hex
    # Preflight, before any signing or pinning: a refusal must
    # leave the shelf exactly as it was.
    if node.trust_list.is_blocked(own_key):
        raise ValueError(
            "your curator key is on this shelf's blocklist; "
            "unblock it ('trust unblock') or publish with "
            "another key — nothing was signed or pinned")
    statement = node.key_statement_for(own_key)
    if statement is not None:
        successor = (
            f" Publish with the successor key "
            f"{statement.successor} "
            f"({statement.successor_pseudonym}) instead."
            if statement.successor else "")
        raise ValueError(
            f"your curator key is "
            f"{'revoked' if statement.kind == 'revoke' else 'rotated away'}"
            f" on this shelf; refusing to sign the classics "
            f"collection with it.{successor} Nothing was signed "
            "or pinned")
    own_named = [
        collection for collection in node.collections.values()
        if collection.curator == own_key
        and collection.name == CLASSICS_COLLECTION_NAME
    ]
    own_series = {c.series for c in own_named if c.series}
    legacy = [c for c in own_named if not c.series]
    if len(own_series) > 1 or len(legacy) > 1 or (own_series and legacy):
        raise ValueError(
            "this shelf holds more than one classics collection "
            f"under your key ({len(own_series)} series"
            f"{', plus a legacy one' if legacy else ''}); "
            "publishing cannot tell which one is the classics "
            "collection — resolve that first; nothing was "
            "signed or pinned")
    existing = [
        collection
        for collection in node.current_collections()
        if collection.curator == own_key
        and collection.name == CLASSICS_COLLECTION_NAME
    ]
    if own_named and not existing:
        # Named classics history exists but nothing current
        # carries the name: the series is forked at its newest
        # version, or was renamed. A fresh series would
        # duplicate the name and hide the fork/rename.
        raise ValueError(
            "your classics collection on this shelf is forked "
            "at its newest version or was renamed, so no "
            "current version carries its name; resolve that "
            "first (a fork needs a new series) — publishing "
            "will not silently start a second one; nothing "
            "was signed or pinned")

    records = list(node.records.values())
    held_ids = {record.work_id for record in records
                if node.has_work(record.work_id)}
    check = check_classics(records, held_ids)
    included = []
    skipped = []
    chosen_ids: set[str] = set()
    classics_included = 0
    for item in check["classics"]:
        held_matches = [match for match in item["matched"]
                        if match["held"]]
        if not held_matches:
            continue
        # One edition per volume: a multi-volume classic
        # shelves every held volume, in volume order, while
        # duplicate editions of one volume are skipped and
        # reported. A classic stated without a volume is
        # volume group 0.
        groups: dict[int, list] = {}
        for match in held_matches:
            groups.setdefault(match.get("volume") or 0,
                              []).append(match)
        chosen_any = False
        for volume in sorted(groups):
            group = groups[volume]
            preferred = [
                match for match in group
                if _language_matches(match["language"],
                                     item["language"])]
            pool = preferred or group
            chosen = min(pool,
                         key=lambda match: match["work_id"])
            for match in group:
                if match is not chosen:
                    skipped.append({
                        "title": item["title"],
                        "author": item["author"],
                        "work_id": match["work_id"],
                        "stated_title": match["title"],
                        "stated_language": match["language"],
                    })
            if chosen["work_id"] in chosen_ids:
                # One work cannot stand for two classics; the
                # duplicate match is reported, not listed twice.
                skipped.append({
                    "title": item["title"],
                    "author": item["author"],
                    "work_id": chosen["work_id"],
                    "stated_title": chosen["title"],
                    "stated_language": chosen["language"],
                })
                continue
            chosen_ids.add(chosen["work_id"])
            chosen_any = True
            included.append({
                "title": item["title"],
                "author": item["author"],
                "language": item["language"],
                "work_id": chosen["work_id"],
                "stated_title": chosen["title"],
                "stated_language": chosen["language"],
                "volume": volume or None,
            })
        if chosen_any:
            classics_included += 1
    if not included:
        raise ValueError(
            "no curated classic is held on this shelf yet "
            f"({check['catalog_only']} catalog-only, "
            f"{check['missing']} missing, of {check['total']}); "
            "supply copies first with add, add-many, or a "
            "reviewed fetch-list, checking the edition in "
            "hand — nothing was signed or pinned")

    work_ids = [item["work_id"] for item in included]
    description = classics_collection_description(
        classics_included, check["total"])
    if existing and existing[0].series \
            and existing[0].work_ids == work_ids \
            and existing[0].description == description:
        collection = existing[0]
        action = "already-current"
    elif existing:
        # A legacy (unversioned) classics collection updates
        # into a series even when its list already matches, so
        # the report always carries a follow ID to hand on.
        collection = node.update_collection(
            identity,
            existing[0].collection_id,
            work_ids=work_ids,
            description=description,
        )
        action = "updated"
    else:
        collection = node.publish_collection(
            identity,
            CLASSICS_COLLECTION_NAME,
            work_ids,
            description=description,
        )
        action = "created"

    # Publishing is the operator saying this shelf keeps these
    # works: pin them and clear any earlier decline, even on an
    # already-current re-run that signed nothing.
    changed = False
    for work_id in work_ids:
        if work_id not in node.pinned:
            node.pinned.add(work_id)
            changed = True
        if work_id in node.declined:
            node.declined.discard(work_id)
            changed = True
    if changed:
        node._save()

    return {
        "collection_action": action,
        "name": collection.name,
        "description": description,
        "collection_id": collection.collection_id,
        "follow_id": collection.follow_id,
        "version": collection.version,
        "included": included,
        "included_count": len(included),
        "classics_included": classics_included,
        "held": check["held"],
        "catalog_only": check["catalog_only"],
        "missing": check["missing"],
        "total": check["total"],
        "skipped_editions": skipped,
        "note": "Matched by stated title and author, accents "
                "and case aside, and only held works are "
                "listed. Publishing asserts the operator "
                "checked the edition or translation in hand; "
                "the signature proves the curator's claim, "
                "not that the bytes are the classic. Each "
                "record states its license and provenance.",
    }
