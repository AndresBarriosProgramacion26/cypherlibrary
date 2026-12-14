"""Fetch lists: build a starter shelf from works already online.

Bulk import (``bulk.py``) turns a folder a curator already has into
signed records. A starter commons usually starts the other way: the
works live in an existing public-domain or open-access collection,
and what a curator can hand around is a *list* — these URLs, with
the title/author/license/provenance the curator asserts for each.
``fetch-list <list.json>`` is that list, format
``cypherlibrary-fetch-list/1``:

    {"format": "cypherlibrary-fetch-list/1",
     "works": [{"url": "https://example.org/dom-casmurro.epub",
                "title": "Dom Casmurro", "author": "Machado de Assis",
                "license": "Public domain",
                "sha256": "<optional hex pin of the exact bytes>"}]}

The posture matches bulk import, adjusted for the network:

- Planning is a dry run that dials nothing and signs nothing. A
  list someone handed you must not make your machine contact
  arbitrary addresses just to preview it; only ``--apply`` fetches,
  after the curator has read the plan.
- HTTPS only by default (``--allow-http`` opts in), and loopback /
  private / local-hostname literal addresses are refused unless
  ``--allow-private`` — a shared list must not turn the curator's
  machine into a probe of their own LAN. Redirects are followed a
  few hops, each re-checked the same way, and an HTTPS URL may not
  redirect down to HTTP. A DNS name that *resolves* to a private
  address is not detected (same known limit as peer announcements):
  only fetch lists from curators you trust, which is the point of
  the dry run.
- Downloads are streamed under per-work and total caps; the
  response's claimed type is ignored and the bytes must match the
  stated format (an EPUB must parse as one, a PDF must carry the
  header, TXT/MD must decode as UTF-8). An entry may pin the exact
  bytes with ``sha256`` (and ``size``): when pinned, different
  bytes are refused, so a list can be shared and re-fetched years
  later without silently signing whatever the URL serves now.
- Rights must be stated somewhere — the entry, a shared
  ``--license``, or the file's own metadata — or the work is
  skipped. Fetching must not become a way to sign unknown-rights
  works into a commons by accident. The text is copied verbatim,
  never verified: the curator's key vouches for the claim.
- Entry fields win; EPUB/PDF metadata fills gaps (see
  ``metadata.py``). When the file states a different title or
  rights than the entry, the report says so instead of silently
  picking one — that mismatch is how a wrong URL shows up.
- Provenance defaults to the source URL with any query string
  stripped (queries can carry tokens; the signed record is
  gossiped). Duplicates and works already held are skipped, so
  re-running ``--apply`` is idempotent.
- ``--proxy socks5://host:port`` routes every download (redirects
  included) through a SOCKS5 proxy with remote name resolution, so
  a collection sees the proxy network instead of the curator and
  ``.onion`` collections are reachable; a dead or refusing proxy
  fails closed and nothing is fetched directly as a fallback. The
  private-address refusal still applies through a proxy: the proxy
  must not become a way for a shared list to probe addresses the
  direct path would refuse.
"""

from __future__ import annotations

import hashlib
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .bulk import MAX_BULK_FILE_BYTES, _merge_tags
from .identity import Identity
from .metadata import MetadataError, extract_epub_metadata, extract_pdf_metadata
from .peers import is_public_address
from .statefile import loads_bounded_json
from .socks import make_proxy_opener, parse_proxy
from .work import work_id_for

FETCH_LIST_FORMAT = "cypherlibrary-fetch-list/1"
MAX_LIST_BYTES = 4 * 1024**2
MAX_FETCH_ENTRIES = 100
MAX_FETCH_WORK_BYTES = MAX_BULK_FILE_BYTES
MAX_FETCH_TOTAL_BYTES = 2 * 1024**3
MAX_REDIRECTS = 5
SUPPORTED_FORMATS = {"epub", "pdf", "txt", "md"}

_TEXT_FIELDS = {  # entry field -> max length (catalog bounds)
    "title": 2_000, "author": 2_000, "edition": 2_000,
    "license": 2_000, "provenance": 2_000,
    "language": 200, "isbn": 200, "doi": 200,
}
_ENTRY_FIELDS = set(_TEXT_FIELDS) | {"url", "year", "tags", "format", "sha256", "size"}


class FetchListError(ValueError):
    """The list cannot be planned at all (bad format/structure)."""


@dataclass
class FetchEntry:
    url: str = ""
    title: str = ""
    author: str = ""
    year: int | None = None
    language: str = ""
    edition: str = ""
    isbn: str = ""
    doi: str = ""
    license: str = ""
    provenance: str = ""
    tags: list[str] = field(default_factory=list)
    format: str = ""
    sha256: str = ""
    size: int | None = None
    problem: str = ""  # why this entry will be skipped; empty = ready

    @property
    def ready(self) -> bool:
        return not self.problem


@dataclass
class FetchPlan:
    entries: list[FetchEntry] = field(default_factory=list)

    @property
    def ready(self) -> list[FetchEntry]:
        return [entry for entry in self.entries if entry.ready]

    @property
    def skipped(self) -> list[FetchEntry]:
        return [entry for entry in self.entries if not entry.ready]


@dataclass
class FetchReport:
    added: list[tuple[str, str]] = field(default_factory=list)  # (title, work ID)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (url, reason)
    notes: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return f"{len(self.added)} added, {len(self.skipped)} skipped"


def url_problem(url: str, *, allow_http: bool = False,
                allow_private: bool = False) -> str:
    """Why this URL may not be fetched, or "" if it may. Pure."""
    if not isinstance(url, str) or not url or len(url) > 2_048:
        return "url missing or too long"
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url):
        return "url contains whitespace or control characters"
    parsed = urlparse(url)
    if parsed.scheme == "http" and not allow_http:
        return "http URL (fetching is HTTPS-only unless --allow-http)"
    if parsed.scheme not in ("http", "https"):
        return f"unsupported URL scheme {parsed.scheme!r}"
    if not parsed.hostname:
        return "url has no host"
    if not parsed.hostname.isascii():
        return ("url host is not ASCII; state an internationalised "
                "name in its punycode spelling")
    if parsed.username or parsed.password:
        return "url embeds credentials"
    if parsed.fragment:
        return "url carries a fragment"
    try:
        parsed.port
    except ValueError:
        return "url port is invalid"
    if not allow_private and not is_public_address(url):
        return ("loopback/private/local address (refused unless "
                "--allow-private; a shared list must not probe your LAN)")
    return ""


def _entry_problem(entry: FetchEntry, *, allow_http: bool,
                   allow_private: bool) -> str:
    problem = url_problem(entry.url, allow_http=allow_http,
                          allow_private=allow_private)
    if problem:
        return problem
    if entry.format not in SUPPORTED_FORMATS:
        return (f"format {entry.format or '(unknown)'} not supported; "
                "state \"format\" as epub/pdf/txt/md")
    if entry.format in ("txt", "md") and not entry.title.strip():
        return ("TXT/MD carries no metadata to take a title from; "
                "state \"title\" in the entry")
    return ""


def parse_fetch_list(data: bytes, *, allow_http: bool = False,
                     allow_private: bool = False) -> FetchPlan:
    """Parse and validate a fetch list. Dials and signs nothing."""
    if len(data) > MAX_LIST_BYTES:
        raise FetchListError(
            f"fetch list is {len(data)} bytes; cap is {MAX_LIST_BYTES}")
    try:
        document = loads_bounded_json(data)
    except ValueError as error:
        raise FetchListError(f"fetch list is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise FetchListError("fetch list must be a JSON object")
    unknown = set(document) - {"format", "works"}
    if unknown:
        raise FetchListError(f"unknown top-level fields: {sorted(unknown)}")
    if document.get("format") != FETCH_LIST_FORMAT:
        raise FetchListError(
            f"format must be {FETCH_LIST_FORMAT!r}, "
            f"got {document.get('format')!r}")
    works = document.get("works")
    if not isinstance(works, list):
        raise FetchListError("\"works\" must be a list")
    if len(works) > MAX_FETCH_ENTRIES:
        raise FetchListError(
            f"{len(works)} entries; cap is {MAX_FETCH_ENTRIES} per list")

    plan = FetchPlan()
    seen_urls: set[str] = set()
    for raw in works:
        entry = FetchEntry()
        plan.entries.append(entry)
        if not isinstance(raw, dict):
            entry.problem = "entry is not a JSON object"
            continue
        unknown = set(raw) - _ENTRY_FIELDS
        if unknown:
            entry.url = raw.get("url") if isinstance(raw.get("url"), str) else ""
            entry.problem = f"unknown fields: {sorted(unknown)}"
            continue
        for name, limit in _TEXT_FIELDS.items():
            value = raw.get(name, "")
            if not isinstance(value, str) or len(value) > limit:
                entry.problem = f"{name} must be a string of at most {limit} characters"
                break
            setattr(entry, name, value)
        if entry.problem:
            entry.url = raw.get("url") if isinstance(raw.get("url"), str) else ""
            continue
        url = raw.get("url", "")
        entry.url = url if isinstance(url, str) else ""
        year = raw.get("year")
        if year is not None and (isinstance(year, bool)
                                 or not isinstance(year, int)
                                 or not -5000 <= year <= 2200):
            entry.problem = "year must be an integer in [-5000, 2200]"
            continue
        entry.year = year
        tags = raw.get("tags", [])
        if (not isinstance(tags, list) or len(tags) > 32
                or not all(isinstance(tag, str) and len(tag) <= 200
                           for tag in tags)):
            entry.problem = "tags must be a list of at most 32 short strings"
            continue
        entry.tags = list(tags)
        sha256 = raw.get("sha256", "")
        if not isinstance(sha256, str) or (sha256 and (
                len(sha256) != 64
                or any(ch not in "0123456789abcdefABCDEF"
                       for ch in sha256))):
            entry.problem = "sha256 must be 64 hex characters"
            continue
        entry.sha256 = sha256.lower()
        size = raw.get("size")
        if size is not None and (isinstance(size, bool)
                                 or not isinstance(size, int)
                                 or not 0 < size <= MAX_FETCH_WORK_BYTES):
            entry.problem = f"size must be an integer in [1, {MAX_FETCH_WORK_BYTES}]"
            continue
        entry.size = size
        stated_format = raw.get("format", "")
        if not isinstance(stated_format, str) or len(stated_format) > 200:
            entry.problem = "format must be a short string"
            continue
        entry.format = stated_format.lower().lstrip(".")
        if not entry.format and entry.url:
            suffix = urlparse(entry.url).path.rsplit(".", 1)
            entry.format = suffix[-1].lower() if len(suffix) == 2 else ""
        if entry.url in seen_urls:
            entry.problem = "duplicate URL earlier in this list"
            continue
        seen_urls.add(entry.url)
        entry.problem = _entry_problem(
            entry, allow_http=allow_http, allow_private=allow_private)
    return plan


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a few redirects, re-checking each target like the first
    URL, and never let HTTPS redirect down to HTTP."""

    max_redirections = MAX_REDIRECTS

    def __init__(self, *, allow_http: bool, allow_private: bool):
        super().__init__()
        self._allow_http = allow_http
        self._allow_private = allow_private

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        problem = url_problem(newurl, allow_http=self._allow_http,
                              allow_private=self._allow_private)
        if (urlparse(req.full_url).scheme == "https"
                and urlparse(newurl).scheme == "http"
                and not self._allow_http):
            problem = problem or "redirect downgrades HTTPS to HTTP"
        if problem:
            raise FetchListError(f"redirect refused: {problem} ({newurl})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_work(entry: FetchEntry, *, allow_http: bool = False,
                  allow_private: bool = False, timeout: float = 30.0,
                  max_bytes: int = MAX_FETCH_WORK_BYTES, opener=None,
                  proxy=None) -> bytes:
    """Fetch one entry's bytes under the caps. Raises FetchListError.

    With ``proxy`` (a ``socks5://host:port`` spec or ProxyConfig)
    every connection, redirects included, goes through that SOCKS5
    proxy or not at all; the checked-redirect and private-address
    rules apply unchanged inside it. ``opener`` is a test seam and
    cannot be combined with ``proxy``.
    """
    if opener is not None and proxy is not None:
        raise FetchListError("pass either opener or proxy, not both")
    proxy_config = None
    if proxy is not None:
        try:
            proxy_config = parse_proxy(proxy)
        except ValueError as error:
            raise FetchListError(f"refused proxy: {error}") from error
    problem = url_problem(entry.url, allow_http=allow_http,
                          allow_private=allow_private)
    if problem:
        raise FetchListError(problem)
    request = urllib.request.Request(
        entry.url,
        headers={"User-Agent": "CypherLibrary/0.1 (fetch-list)",
                 "Accept": "application/epub+zip, application/pdf, text/plain, */*"},
    )
    redirect = _CheckedRedirect(allow_http=allow_http,
                                allow_private=allow_private)
    if opener is not None:
        open_url = opener
    elif proxy_config is not None:
        open_url = make_proxy_opener(
            proxy_config, extra_handlers=[redirect]).open
    else:
        # ProxyHandler({}): environment proxy variables must not
        # silently reroute a download the operator asked to fetch
        # directly (or, with --proxy above, unroute one).
        open_url = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), redirect).open
    try:
        with open_url(request, timeout=timeout) as response:
            final_url = response.geturl() if hasattr(response, "geturl") else ""
            if final_url and final_url != entry.url:
                problem = url_problem(final_url, allow_http=allow_http,
                                      allow_private=allow_private)
                if problem:
                    raise FetchListError(f"redirect refused: {problem}")
            status = getattr(response, "status", 200)
            if status != 200:
                raise FetchListError(f"server answered HTTP {status}")
            declared = response.headers.get("Content-Length") \
                if getattr(response, "headers", None) else None
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise FetchListError(
                    f"declared size {declared} exceeds the per-work "
                    f"cap of {max_bytes} bytes")
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise FetchListError(
                        f"download exceeds the per-work cap of "
                        f"{max_bytes} bytes")
                chunks.append(chunk)
            return b"".join(chunks)
    except FetchListError:
        raise
    except urllib.error.HTTPError as error:
        raise FetchListError(f"server answered HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise FetchListError(f"fetch failed: {error}") from error


def _default_provenance(url: str) -> str:
    parsed = urlparse(url)
    return f"Fetched from {parsed.scheme}://{parsed.netloc}{parsed.path}"[:2_000]


def apply_fetch_list(node, identity: Identity, plan: FetchPlan, *,
                     language: str = "", license: str = "",
                     provenance: str = "", tags: list[str] | None = None,
                     allow_http: bool = False, allow_private: bool = False,
                     timeout: float = 30.0,
                     max_work_bytes: int = MAX_FETCH_WORK_BYTES,
                     max_total_bytes: int = MAX_FETCH_TOTAL_BYTES,
                     downloader=None, proxy=None) -> FetchReport:
    """Fetch, verify, sign, and pin every ready entry that checks out.

    ``proxy`` routes every download through that SOCKS5 proxy (see
    :func:`download_work`); it is validated before anything dials,
    so a malformed proxy refuses the whole pass instead of failing
    entry by entry. A custom ``downloader`` replaces fetching
    entirely and cannot be combined with ``proxy``.
    """
    if downloader is not None and proxy is not None:
        raise FetchListError("pass either downloader or proxy, not both")
    if proxy is not None:
        try:
            proxy = parse_proxy(proxy)
        except ValueError as error:
            raise FetchListError(f"refused proxy: {error}") from error
    if node.key_statement_for(identity.public_key_hex) is not None:
        raise FetchListError(
            f"curator key {identity.pseudonym} is revoked or rotated "
            "away on this shelf; sign with the successor key instead")
    fetch = downloader or (lambda entry: download_work(
        entry, allow_http=allow_http, allow_private=allow_private,
        timeout=timeout, max_bytes=max_work_bytes, proxy=proxy))
    report = FetchReport()
    held = {wid for wid in node.pinned if node.has_work(wid)}
    seen: set[str] = set()
    downloaded_total = 0
    for entry in plan.entries:
        if not entry.ready:
            report.skipped.append((entry.url, entry.problem))
            continue
        if downloaded_total >= max_total_bytes:
            report.skipped.append(
                (entry.url, f"total download cap of {max_total_bytes} "
                            "bytes reached; fetch the rest in another pass"))
            continue
        try:
            data = fetch(entry)
        except FetchListError as error:
            report.skipped.append((entry.url, str(error)))
            continue
        downloaded_total += len(data)
        if not data:
            report.skipped.append((entry.url, "empty download"))
            continue
        if entry.size is not None and len(data) != entry.size:
            report.skipped.append(
                (entry.url, f"size pin mismatch: list states "
                            f"{entry.size} bytes, fetched {len(data)}"))
            continue
        if entry.sha256 and hashlib.sha256(data).hexdigest() != entry.sha256:
            report.skipped.append(
                (entry.url, "sha256 pin mismatch: the URL no longer "
                            "serves the bytes this list vouches for"))
            continue
        work_id = work_id_for(data)
        if work_id in held:
            report.skipped.append((entry.url, "already held on this shelf"))
            continue
        if work_id in seen:
            report.skipped.append(
                (entry.url, "duplicate bytes earlier in this list"))
            continue

        found = None
        if entry.format in ("epub", "pdf"):
            extract = (extract_epub_metadata if entry.format == "epub"
                       else extract_pdf_metadata)
            try:
                found = extract(data)
            except MetadataError as error:
                report.skipped.append(
                    (entry.url, f"bytes do not match the stated "
                                f"{entry.format} format: {error}"))
                continue
        else:  # txt / md
            try:
                data.decode("utf-8-sig")
            except UnicodeDecodeError:
                report.skipped.append(
                    (entry.url, "bytes are not UTF-8 text; refusing to "
                                "sign them as TXT/MD"))
                continue

        title = entry.title or (found.title if found else "")
        if not title.strip():
            report.skipped.append(
                (entry.url, "no title in the entry or the file's "
                            "metadata; state one in the entry"))
            continue
        license_text = entry.license or license or (found.rights if found else "")
        if not license_text.strip():
            report.skipped.append(
                (entry.url, "no license/rights stated in the entry, "
                            "the shared --license, or the file; "
                            "refusing to sign unknown rights"))
            continue
        if found and entry.title and found.title and \
                found.title.strip().lower() != entry.title.strip().lower():
            report.notes.append(
                f"{entry.url}: entry title {entry.title!r} kept, but "
                f"the file states {found.title!r} — check this is "
                "the work you meant")
        if found and entry.license and found.rights and \
                found.rights.strip().lower() != entry.license.strip().lower():
            report.notes.append(
                f"{entry.url}: entry license {entry.license!r} kept, "
                f"but the file states {found.rights!r}")
        try:
            record = node.add_work(
                data, identity, title=title,
                author=entry.author or (found.author if found else ""),
                year=entry.year if entry.year is not None
                else (found.year if found else None),
                language=entry.language or (found.language if found else "")
                or language,
                edition=entry.edition,
                isbn=entry.isbn or (found.isbn if found else ""),
                doi=entry.doi or (found.doi if found else ""),
                license=license_text,
                provenance=entry.provenance or provenance
                or _default_provenance(entry.url),
                tags=_merge_tags(
                    [*entry.tags, *(found.tags if found else [])],
                    list(tags or [])),
                format=entry.format, save=False,
            )
        except ValueError as error:
            # e.g. the entry's title carries terminal controls:
            # skip this entry, keep fetching the rest.
            report.skipped.append((entry.url, str(error)))
            continue
        seen.add(work_id)
        report.added.append((record.title, record.work_id))
    if report.added:
        node._save()
    return report
