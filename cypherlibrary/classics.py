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

Honest limits, stated plainly: this is a list, not a collection.
No text is bundled, no download address is given, and nothing is
fetched. The operator supplies the copies — with ``add``,
``add-many``, or a reviewed ``fetch-list`` — and must check the
edition in hand, because a modern translation, a modern editor's
notes and apparatus, or a modern typesetting can still be under
copyright even when the underlying work is not. Use the original
text or a translation that is itself in the public domain, and say
which one it is in the record's license and provenance, so the next
volunteer can check the claim instead of trusting it.

The list mixes Portuguese-language classics with world literature
in its original languages. It is a starting shelf, not a canon:
curators are expected to argue with it and publish their own
collections; that argument, signed and replicated, is the point of
the software.

``publish_classics`` is the step from list to shelf: it takes the
classics whose bytes this shelf actually holds (matched by stated
title and author, as in ``check_classics``), one edition per
classic, and signs them as a followable collection under the
operator's curator key. Publishing asserts the operator checked
the edition in hand; the signature proves the curator's claim,
never that the bytes are the classic.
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


def _entry(title, author, death, published, language, note):
    return ClassicEntry(
        title=title,
        author=author,
        author_death_year=death,
        first_published_year=published,
        language=language,
        rights_basis=_rights_basis(death),
        curation_note=note,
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
    by_title: dict[str, list] = {}
    for record in records:
        by_title.setdefault(_fold(record.title), []).append(record)
    checked = []
    counts = {"held": 0, "catalog-only": 0, "missing": 0}
    for entry in entries:
        matched = []
        seen_work_ids = set()
        for form in _title_forms(entry.title):
            for record in by_title.get(form, []):
                if record.work_id in seen_work_ids:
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
                "under another title does not match. Supply "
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

    Only held matches are included, one per classic, in
    classics-list order: a held edition stating the original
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
    for item in check["classics"]:
        held_matches = [match for match in item["matched"]
                        if match["held"]]
        if not held_matches:
            continue
        preferred = [
            match for match in held_matches
            if _language_matches(match["language"],
                                 item["language"])]
        pool = preferred or held_matches
        chosen = min(pool, key=lambda match: match["work_id"])
        for match in held_matches:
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
        included.append({
            "title": item["title"],
            "author": item["author"],
            "language": item["language"],
            "work_id": chosen["work_id"],
            "stated_title": chosen["title"],
            "stated_language": chosen["language"],
        })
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
        len(included), check["total"])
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
