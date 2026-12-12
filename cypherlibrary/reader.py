"""The reader: browse and read your own shelf in a browser, locally.

Discovery lets shelves find each other; the reader is what a person
actually opens. It serves the node's *local* catalog — search runs on
this machine, over records this node already holds, so reading works
offline and no search server sees what you look for. TXT/MD works open
in place; PDF/EPUB (and anything else) download as verified bytes for
a local reader app. Nothing here fetches from peers: if a work is
catalog-only on this shelf, the page says so, and syncing is the
operator's explicit action (``sync`` / ``sync-known``), never a side
effect of clicking a title.

Two trust rules shape this module:

* **Catalog metadata is untrusted.** Anyone can sign a record with a
  title full of markup, so every field is HTML-escaped, downloads are
  always attachments with ``nosniff`` (a work claiming to be a PDF but
  containing HTML must not execute in the reader's origin), and the
  pages carry a restrictive Content-Security-Policy with no scripts.
* **The reader is for this machine.** It binds loopback by default and,
  when bound to loopback, refuses requests whose ``Host`` header is
  not a loopback name — otherwise any website the operator visits
  could resolve its own hostname to 127.0.0.1 (DNS rebinding) and read
  the shelf. Binding beyond loopback is the operator's explicit
  choice and publishes every held work to whoever can reach the port;
  the CLI warns when asked to do that. Serving peers is ``serve``;
  this is for reading.
"""

from __future__ import annotations

import html
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from .catalog import CatalogRecord, Collection
from .node import Node
from .work import IntegrityError, is_hex, is_valid_work_id

MAX_QUERY_LENGTH = 500
MAX_RESULTS = 100
# In-place reading is for comfort, not bulk transfer: a huge text work
# shows its beginning and offers the verified download for the rest.
MAX_READ_CHARS = 1_000_000

_READABLE_FORMATS = {"txt", "md"}
_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "epub": "application/epub+zip",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
_PAGE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)

_STYLE = """
body{font-family:Georgia,serif;max-width:46rem;margin:2rem auto;padding:0 1rem;
line-height:1.55;color:#1a1a1a;background:#fdfcf8}
a{color:#5b3a8e} nav a{margin-right:1rem}
.work{border-bottom:1px solid #ddd;padding:.6rem 0}
.badge{font-size:.8rem;border:1px solid #999;border-radius:.6rem;padding:.05rem .5rem}
.meta{color:#555;font-size:.92rem} pre{white-space:pre-wrap;word-wrap:break-word;
font-family:Georgia,serif;font-size:1.02rem}
input[type=search]{width:70%;padding:.4rem;font-size:1rem}
""".strip()


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _page(title: str, body: str) -> bytes:
    return (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>{_esc(title)} — CypherLibrary</title><style>{_STYLE}</style></head>"
        "<body><nav><a href=\"/\">Shelf</a><a href=\"/collections\">Collections</a></nav>"
        f"{body}</body></html>"
    ).encode("utf-8")


def _search_form(query: str = "") -> str:
    return (
        "<form action=\"/search\" method=\"get\">"
        f"<input type=\"search\" name=\"q\" maxlength=\"{MAX_QUERY_LENGTH}\" "
        f"value=\"{_esc(query)}\" placeholder=\"Search title, author, tags…\">"
        "<button type=\"submit\">Search</button></form>"
    )


def _record_line(node: Node, record: CatalogRecord) -> str:
    held = node.has_work(record.work_id)
    badges = []
    if record.work_id in node.pinned and held:
        badges.append("on your shelf")
    elif held:
        badges.append("held here")
    else:
        badges.append("catalog only — sync from a peer to read")
    year = f" ({record.year})" if record.year else ""
    fmt = f" [{_esc(record.format)}]" if record.format else ""
    return (
        "<div class=\"work\">"
        f"<a href=\"/work/{quote(record.work_id)}\">{_esc(record.title)}</a>"
        f" — {_esc(record.author or 'unknown author')}{year}{fmt} "
        f"<span class=\"badge\">{_esc(badges[0])}</span>"
        f"<div class=\"meta\">catalogued by "
        f"<a href=\"/curator/{quote(record.curator)}\">{_esc(record.curator_pseudonym)}</a>"
        f"{' · ' + _esc(record.license) if record.license else ''}</div></div>"
    )


def _dedupe_by_work(records: list[CatalogRecord]) -> list[CatalogRecord]:
    """One line per work on browse/search pages; every record for the
    work is still shown on its own page."""
    seen: dict[str, CatalogRecord] = {}
    for record in records:
        seen.setdefault(record.work_id, record)
    return list(seen.values())


def _slug(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()
    return slug[:80] or "work"


class Reader:
    """Renders pages from one node. Split from the HTTP handler so the
    rendering rules (escaping, held vs catalog-only) are testable
    without sockets."""

    def __init__(self, node: Node) -> None:
        self.node = node

    def home(self) -> bytes:
        records = _dedupe_by_work(
            sorted(self.node.records.values(), key=lambda r: r.title.lower())
        )[:MAX_RESULTS]
        stats = self.node.stats()
        body = (
            "<h1>Your shelf</h1>"
            f"<p class=\"meta\">{stats['records']} catalog record(s), "
            f"{stats['works_held']} work(s) held here, "
            f"{stats['collections']} collection(s). "
            "Search runs locally; nothing leaves this machine.</p>"
            + _search_form()
            + ("".join(_record_line(self.node, r) for r in records)
               or "<p>The catalog is empty. Add a work or sync from a peer.</p>")
        )
        return _page("Your shelf", body)

    def search(self, query: str) -> bytes:
        query = query[:MAX_QUERY_LENGTH]
        results = _dedupe_by_work(self.node.search(query, limit=MAX_RESULTS))
        body = (
            f"<h1>Search</h1>{_search_form(query)}"
            f"<p class=\"meta\">{len(results)} work(s) match in the local catalog.</p>"
            + ("".join(_record_line(self.node, r) for r in results)
               or "<p>No matches. You only find what this shelf has seen — "
                  "sync from more peers to widen the catalog.</p>")
        )
        return _page("Search", body)

    def work_page(self, work_id: str) -> bytes | None:
        records = self.node.records_for(work_id)
        if not records and work_id not in self.node.manifests:
            return None
        held = self.node.has_work(work_id)
        title = records[0].title if records else work_id
        parts = [f"<h1>{_esc(title)}</h1>"]
        if held:
            readable = any(r.format in _READABLE_FORMATS for r in records)
            if readable:
                parts.append(f"<p><a href=\"/read/{quote(work_id)}\">Read here</a> · ")
            else:
                parts.append("<p>")
            parts.append(
                f"<a href=\"/download/{quote(work_id)}\">Download verified copy</a></p>"
                "<p class=\"meta\">Bytes are hash-verified against the work ID "
                "before they are handed over.</p>"
            )
        else:
            parts.append(
                "<p><span class=\"badge\">catalog only</span> This shelf knows "
                "the work but does not hold its chunks. Sync from a peer that "
                "pins it (<code>sync</code> / <code>sync-known</code>); opening "
                "this page never dials anyone.</p>"
            )
        for record in records:
            rows = [
                ("Author", record.author), ("Year", record.year),
                ("Language", record.language), ("Edition", record.edition),
                ("Format", record.format), ("ISBN", record.isbn),
                ("DOI", record.doi), ("License / rights", record.license),
                ("Provenance", record.provenance),
                ("Tags", ", ".join(record.tags)),
                ("Size", f"{record.size} bytes" if record.size else ""),
            ]
            parts.append("<div class=\"work\">" + "".join(
                f"<div><strong>{_esc(k)}:</strong> {_esc(v)}</div>"
                for k, v in rows if v not in ("", None)
            ))
            parts.append(
                f"<div class=\"meta\">catalogued by <a href=\"/curator/{quote(record.curator)}\">"
                f"{_esc(record.curator_pseudonym)}</a></div></div>"
            )
        editions = self.node.editions_of(work_id)
        if editions:
            parts.append("<h2>Other editions</h2>" + "".join(
                _record_line(self.node, r) for r in _dedupe_by_work(editions)
            ))
        parts.append(f"<p class=\"meta\">Work ID: <code>{_esc(work_id)}</code></p>")
        return _page(title, "".join(parts))

    def read_page(self, work_id: str) -> bytes | None:
        """TXT/MD in place, escaped. Returns None when the work is not
        held or no record claims a readable format."""
        records = self.node.records_for(work_id)
        if not any(r.format in _READABLE_FORMATS for r in records):
            return None
        try:
            data = self.node.get_work(work_id)
        except (KeyError, IntegrityError):
            return None
        text = data.decode("utf-8", errors="replace")
        truncated = len(text) > MAX_READ_CHARS
        title = records[0].title
        body = (
            f"<h1>{_esc(title)}</h1>"
            f"<p class=\"meta\"><a href=\"/work/{quote(work_id)}\">About this work</a> · "
            f"<a href=\"/download/{quote(work_id)}\">Download verified copy</a></p>"
            f"<pre>{_esc(text[:MAX_READ_CHARS])}</pre>"
            + ("<p class=\"meta\">Shown in part; download for the full verified text.</p>"
               if truncated else "")
        )
        return _page(title, body)

    def download(self, work_id: str) -> tuple[bytes, str, str] | None:
        """(verified bytes, content type, filename) or None. The
        filename and type come from a whitelist, never raw metadata:
        a hostile title must not become a path or a header."""
        records = self.node.records_for(work_id)
        try:
            data = self.node.get_work(work_id)
        except (KeyError, IntegrityError):
            return None
        fmt = next((r.format for r in records if r.format in _CONTENT_TYPES), "")
        title = records[0].title if records else "work"
        return data, _CONTENT_TYPES.get(fmt, "application/octet-stream"), \
            f"{_slug(title)}.{fmt or 'bin'}"

    def collections_page(self) -> bytes:
        collections = sorted(
            self.node.collections.values(), key=lambda c: c.name.lower()
        )[:MAX_RESULTS]
        items = "".join(
            "<div class=\"work\">"
            f"<a href=\"/collection/{quote(c.collection_id)}\">{_esc(c.name)}</a>"
            f" <span class=\"meta\">{len(c.work_ids)} work(s), by "
            f"<a href=\"/curator/{quote(c.curator)}\">{_esc(c.curator_pseudonym)}</a></span>"
            f"{'<div>' + _esc(c.description) + '</div>' if c.description else ''}</div>"
            for c in collections
        )
        return _page("Collections",
                     "<h1>Collections</h1><p class=\"meta\">Signed reading lists. "
                     "Following one is your choice; none is canonical.</p>"
                     + (items or "<p>No collections on this shelf yet.</p>"))

    def collection_page(self, collection_id: str) -> bytes | None:
        collection: Collection | None = self.node.collections.get(collection_id)
        if collection is None:
            return None
        parts = [f"<h1>{_esc(collection.name)}</h1>"]
        if collection.description:
            parts.append(f"<p>{_esc(collection.description)}</p>")
        parts.append(
            f"<p class=\"meta\">by <a href=\"/curator/{quote(collection.curator)}\">"
            f"{_esc(collection.curator_pseudonym)}</a> · {len(collection.work_ids)} work(s)</p>"
        )
        for work_id in collection.work_ids[:MAX_RESULTS]:
            records = self.node.records_for(work_id)
            if records:
                parts.append(_record_line(self.node, records[0]))
            else:
                parts.append(
                    f"<div class=\"work\"><code>{_esc(work_id)}</code> "
                    "<span class=\"badge\">not in local catalog</span></div>"
                )
        return _page(collection.name, "".join(parts))

    def curator_page(self, curator: str) -> bytes | None:
        records = [r for r in self.node.records.values() if r.curator == curator]
        collections = [c for c in self.node.collections.values() if c.curator == curator]
        if not records and not collections:
            return None
        pseudonym = (records or collections)[0].curator_pseudonym
        parts = [
            f"<h1>{_esc(pseudonym)}</h1>",
            "<p class=\"meta\">A pseudonymous curator key. Following a curator "
            "means trusting their judgement, not an account or a name.</p>",
        ]
        if collections:
            parts.append("<h2>Collections</h2>" + "".join(
                f"<div class=\"work\"><a href=\"/collection/{quote(c.collection_id)}\">"
                f"{_esc(c.name)}</a></div>" for c in collections
            ))
        if records:
            parts.append("<h2>Catalogued works</h2>" + "".join(
                _record_line(self.node, r)
                for r in _dedupe_by_work(
                    sorted(records, key=lambda r: r.title.lower())
                )[:MAX_RESULTS]
            ))
        return _page(pseudonym, "".join(parts))


def _is_loopback_bind(host: str) -> bool:
    return host in _LOOPBACK_HOSTS or host.startswith("127.")


def _host_header_is_loopback(header: str | None) -> bool:
    if not header:
        return False
    host = header.strip().lower()
    if host.startswith("["):  # [::1]:8789
        host = host[1:].split("]", 1)[0]
    else:
        host = host.split(":", 1)[0]
    return host in _LOOPBACK_HOSTS or host.startswith("127.")


def make_reader_server(
    node: Node, host: str = "127.0.0.1", port: int = 0
) -> ThreadingHTTPServer:
    reader = Reader(node)
    loopback_only = _is_loopback_bind(host)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep output clean
            pass

        def _send(self, body: bytes, content_type: str, status: int = 200,
                  extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _html(self, body: bytes | None):
            if body is None:
                body = _page("Not found", "<h1>Not found</h1>"
                             "<p>That is not on this shelf.</p>")
                self._send(body, "text/html; charset=utf-8", status=404,
                           extra={"Content-Security-Policy": _PAGE_CSP})
            else:
                self._send(body, "text/html; charset=utf-8",
                           extra={"Content-Security-Policy": _PAGE_CSP})

        def do_GET(self):
            if loopback_only and not _host_header_is_loopback(self.headers.get("Host")):
                # DNS-rebinding guard: a public hostname resolving to
                # loopback must not read the shelf through the browser.
                self._send(b"forbidden host", "text/plain; charset=utf-8", status=403)
                return
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/":
                self._html(reader.home())
            elif path == "/search":
                query = parse_qs(parsed.query).get("q", [""])[0]
                self._html(reader.search(query))
            elif path == "/collections":
                self._html(reader.collections_page())
            elif path.startswith("/work/"):
                work_id = path.removeprefix("/work/")
                self._html(reader.work_page(work_id)
                           if is_valid_work_id(work_id) else None)
            elif path.startswith("/read/"):
                work_id = path.removeprefix("/read/")
                self._html(reader.read_page(work_id)
                           if is_valid_work_id(work_id) else None)
            elif path.startswith("/download/"):
                work_id = path.removeprefix("/download/")
                result = reader.download(work_id) if is_valid_work_id(work_id) else None
                if result is None:
                    self._html(None)
                else:
                    data, content_type, filename = result
                    self._send(data, content_type, extra={
                        "Content-Disposition": f'attachment; filename="{filename}"',
                        # Even if a viewer ignores the attachment, the
                        # bytes get no origin privileges.
                        "Content-Security-Policy": "sandbox",
                    })
            elif path.startswith("/collection/"):
                self._html(reader.collection_page(path.removeprefix("/collection/")))
            elif path.startswith("/curator/"):
                curator = path.removeprefix("/curator/")
                self._html(reader.curator_page(curator)
                           if is_hex(curator, 64) else None)
            else:
                self._html(None)

    return ThreadingHTTPServer((host, port), Handler)


def serve_reader(node: Node, host: str = "127.0.0.1", port: int = 8789) -> None:
    server = make_reader_server(node, host, port)
    print(f"Reader for {node.name} at http://{host}:{server.server_address[1]} "
          "(Ctrl+C to stop)")
    if not _is_loopback_bind(host):
        print("Warning: bound beyond loopback — anyone who can reach this "
              "port can read every work held here. Use `serve` for peers.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def serve_reader_in_thread(node: Node, host: str = "127.0.0.1", port: int = 0):
    """Start the reader in a background thread (tests/demo)."""
    server = make_reader_server(node, host, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://{host}:{server.server_address[1]}"
