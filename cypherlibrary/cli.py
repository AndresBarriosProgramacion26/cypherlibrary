"""Command-line interface: add, search, get, list, sync, serve.

Examples:
    python -m cypherlibrary.cli --data ./shelf add book.pdf \
        --title "Some Title" --author "Some Author" --year 1911 \
        --language en --license "Public domain"
    python -m cypherlibrary.cli --data ./shelf search "some title"
    python -m cypherlibrary.cli --data ./shelf get cl1-<hash> --out book.pdf
    python -m cypherlibrary.cli --data ./shelf sync http://peer.example:8788
    python -m cypherlibrary.cli --data ./shelf serve --port 8788

The curator key is created on first use and stored in the data
directory (``curator.key``, hex). It identifies your catalog records
pseudonymously; guard it like a diary key. Reading and searching never
need it.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

from .bulk import BulkError, apply_bulk_import, plan_bulk_import
from .fetchlist import (
    MAX_LIST_BYTES,
    FetchListError,
    apply_fetch_list,
    parse_fetch_list,
)
from .bundle import MAX_BUNDLE_BYTES, BundleError, export_bundle, import_bundle
from .identity import Identity, pseudonym_for
from .keystatements import (
    KIND_REVOKE,
    MAX_REASON_LENGTH,
    revoke_statement,
    rotate_statement,
)
from .metadata import MetadataError, extract_epub_metadata, extract_pdf_metadata
from .node import Node
from .peers import (
    MAX_DIRECTORY_BYTES,
    DirectoryError,
    announce,
    import_directory,
    is_valid_peer_address,
    publish_directory,
    serialize_directory,
)
from .policy import PinPolicy
from .portmap import (
    PortMapError,
    gateway_from_description,
    map_port,
    unmap_port,
)
from .ratelimit import RateLimiter
from .reader import serve_reader
from .search import SearchFilters
from .socks import parse_proxy
from .trust import (
    MAX_BLOCKLIST_BYTES,
    BlocklistError,
    normalize_curator_key,
    parse_blocklist,
    sign_blocklist,
)
from .reachability import assess_address, probe_address
from .work import IntegrityError


def _load_or_create_identity(
    data_dir: Path, filename: str = "curator.key", label: str = "curator"
) -> Identity:
    key_file = data_dir / filename
    if key_file.exists():
        return Identity.from_private_hex(key_file.read_text(encoding="utf-8").strip())
    identity = Identity.generate()
    data_dir.mkdir(parents=True, exist_ok=True)
    key_file.write_text(identity.private_key_hex + "\n", encoding="utf-8")
    try:
        key_file.chmod(0o600)
    except OSError:
        pass
    print(f"Created {label} identity {identity.pseudonym} (key in {key_file})")
    return identity


def _printable(text: str) -> str:
    """Untrusted names (a directory's, a peer's) reach the terminal:
    strip control characters so a hostile file cannot repaint the
    operator's screen with escape sequences."""
    return "".join(char if char.isprintable() else "?" for char in text)


def _date_of(timestamp: int) -> str:
    return datetime.datetime.fromtimestamp(
        timestamp, datetime.timezone.utc).date().isoformat()


def _until_timestamp(text: str) -> int:
    """A pledge expiry date (YYYY-MM-DD) as the end of that day UTC,
    so 'until 2027-01-01' keeps the pledge through that date."""
    day = datetime.date.fromisoformat(text)
    moment = datetime.datetime(
        day.year, day.month, day.day, 23, 59, 59,
        tzinfo=datetime.timezone.utc)
    return int(moment.timestamp())


def _checked_proxy(spec):
    """None for no proxy, a ProxyConfig, or False after printing why
    the operator's --proxy value is refused (before anything dials)."""
    if spec is None:
        return None
    try:
        return parse_proxy(spec)
    except ValueError as error:
        print(f"Refused --proxy: {error}", file=sys.stderr)
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cypherlibrary", description="CypherLibrary — a library no one can burn.")
    parser.add_argument("--data", default="./cypherlibrary-data", help="node data directory")
    parser.add_argument("--name", default="my-shelf", help="node name")
    parser.add_argument(
        "--max-storage-mb", type=float, default=None, metavar="MB",
        help="disk budget for stored chunks; sync skips works that "
        "would exceed it instead of filling the disk",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="add a work (PDF/EPUB/TXT/MD/...) with catalog metadata")
    add.add_argument("file")
    add.add_argument("--title", default="",
                     help="work title (or take it from the file with "
                     "--use-epub-metadata / --use-pdf-metadata)")
    metadata_flags = add.add_mutually_exclusive_group()
    metadata_flags.add_argument(
        "--use-epub-metadata", action="store_true",
        help="prefill title/author/year/language/isbn/doi/tags/rights "
        "from the EPUB's own metadata; any field given explicitly wins")
    metadata_flags.add_argument(
        "--use-pdf-metadata", action="store_true",
        help="prefill title/author/year/language/isbn/doi/tags/rights "
        "from the PDF's XMP / Info metadata; any field given "
        "explicitly wins")
    add.add_argument("--author", default="")
    add.add_argument("--year", type=int, default=None)
    add.add_argument("--language", default="")
    add.add_argument("--edition", default="")
    add.add_argument("--isbn", default="")
    add.add_argument("--doi", default="")
    add.add_argument("--license", default="")
    add.add_argument("--provenance", default="")
    add.add_argument("--tags", default="", help="comma-separated")
    add.add_argument("--edition-of", default="", help="work ID of another edition")

    add_many = sub.add_parser(
        "add-many",
        help="bulk-import a folder of EPUB/PDF/TXT/MD works; plans "
        "first and signs nothing until --apply")
    add_many.add_argument("folder")
    add_many.add_argument("--apply", action="store_true",
                          help="actually sign and pin the planned works "
                          "(without it, this is a dry run)")
    add_many.add_argument("--recursive", action="store_true",
                          help="also import from subfolders")
    add_many.add_argument("--language", default="",
                          help="shared language, fills gaps only")
    add_many.add_argument("--license", default="",
                          help="shared license/rights, fills gaps only; "
                          "a file's own stated rights win")
    add_many.add_argument("--provenance", default="",
                          help="where this collection came from, "
                          "recorded on every record")
    add_many.add_argument("--tags", default="",
                          help="comma-separated tags added to every work")

    fetch_list = sub.add_parser(
        "fetch-list",
        help="fetch works from a curator's URL list (existing "
        "public-domain/open-access collections); plans first, dialing "
        "and signing nothing until --apply")
    fetch_list.add_argument("file", help="fetch-list JSON file")
    fetch_list.add_argument("--apply", action="store_true",
                            help="actually fetch, verify, sign, and pin "
                            "(without it, this is a dry run that dials "
                            "nothing)")
    fetch_list.add_argument("--allow-http", action="store_true",
                            help="also fetch plain-http URLs "
                            "(HTTPS-only by default)")
    fetch_list.add_argument("--allow-private", action="store_true",
                            help="also fetch loopback/private addresses "
                            "(LAN collections; refused by default so a "
                            "shared list cannot probe your network)")
    fetch_list.add_argument("--language", default="",
                            help="shared language, fills gaps only")
    fetch_list.add_argument("--license", default="",
                            help="shared license/rights, fills gaps "
                            "only; an entry's own license wins, and a "
                            "work with no rights stated anywhere is "
                            "skipped")
    fetch_list.add_argument("--provenance", default="",
                            help="where this collection came from; "
                            "defaults to each work's source URL")
    fetch_list.add_argument("--tags", default="",
                            help="comma-separated tags added to every work")
    fetch_list.add_argument("--timeout", type=float, default=30.0,
                            help="seconds to wait per download (default 30)")

    search = sub.add_parser(
        "search",
        help="search the local catalog, optionally narrowed by facet "
        "filters (language/format/tag/author/year/curator/held); "
        "with filters and no query, browse that slice")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--full-text", action="store_true",
                        help="search inside held TXT/MD/EPUB/PDF works "
                             "instead of the catalog (catalog-only works "
                             "are never fetched to search them)")
    search.add_argument("--language", action="append", default=[],
                        help="only this language, e.g. pt (repeatable; "
                             "any listed language matches)")
    search.add_argument("--format", action="append", default=[],
                        help="only this format, e.g. pdf (repeatable)")
    search.add_argument("--tag", action="append", default=[],
                        help="only works with this tag/subject "
                             "(repeatable, accent-insensitive)")
    search.add_argument("--author", default="",
                        help="only works whose author matches these "
                             "words (accent-insensitive)")
    search.add_argument("--year-from", type=int, default=None,
                        help="only works dated this year or later "
                             "(works with no stated year are excluded)")
    search.add_argument("--year-to", type=int, default=None,
                        help="only works dated this year or earlier")
    search.add_argument("--curator", default="",
                        help="only records signed by this curator key "
                             "(full 64 hex, or its first 8+ characters)")
    search.add_argument("--held-only", action="store_true",
                        help="only works whose chunks this shelf holds")
    search.add_argument("--limit", type=int, default=50,
                        help="show at most this many results (default 50)")

    get = sub.add_parser("get", help="retrieve and verify a work by ID")
    get.add_argument("work_id")
    get.add_argument("--out", required=True)

    export_catalog = sub.add_parser(
        "export-catalog",
        help="write the catalog (records, collections, manifests, fresh "
        "peer announcements; no work bytes, no keys) to a bundle file",
    )
    export_catalog.add_argument("file")

    import_catalog = sub.add_parser(
        "import-catalog",
        help="import a catalog bundle file (verified entry by entry; "
        "nothing is pinned, fetched, or dialed)",
    )
    import_catalog.add_argument("file")

    policy_cmd = sub.add_parser(
        "policy", help="show or set what this shelf pins on sync "
        "(languages/tags/formats/curators/collections/size); "
        "persisted in the data directory"
    )
    policy_sub = policy_cmd.add_subparsers(dest="policy_command", required=True)
    policy_sub.add_parser("show", help="show the current pinning policy")
    policy_set = policy_sub.add_parser(
        "set", help="replace the pinning policy; each option may repeat, "
        "an omitted option means no restriction on that dimension"
    )
    policy_set.add_argument("--language", action="append", default=[],
                            help="pin only this language, e.g. pt (repeatable)")
    policy_set.add_argument("--tag", action="append", default=[],
                            help="pin only works with this tag/subject (repeatable)")
    policy_set.add_argument("--format", action="append", default=[],
                            help="pin only this format, e.g. pdf (repeatable)")
    policy_set.add_argument("--curator", action="append", default=[],
                            help="pin only records signed by this curator "
                            "public key, hex (repeatable)")
    policy_set.add_argument("--collection", action="append", default=[],
                            help="pin only works listed in this collection: "
                            "a follow ID (cl1ser-...@<curator-key>, from "
                            "'collection list') follows its current "
                            "version as the curator updates it; a version "
                            "ID (cl1col-...) pins that version only "
                            "(repeatable)")
    policy_set.add_argument("--max-work-mb", type=float, default=0,
                            help="pin no single work larger than this many MB")
    policy_sub.add_parser("clear", help="pin everything offered again")

    trust_cmd = sub.add_parser(
        "trust", help="local curator blocklist: refuse a curator's "
        "records and collections at sync and bundle import, and purge "
        "the ones already held (local to this shelf; blocks a key, "
        "not a person)"
    )
    trust_sub = trust_cmd.add_subparsers(dest="trust_command", required=True)
    trust_sub.add_parser("list", help="list blocked curator keys")
    trust_block = trust_sub.add_parser(
        "block", help="block a curator public key (64 hex; 'search' "
        "shows it) and purge their records/collections from this shelf"
    )
    trust_block.add_argument("curator_key")
    trust_unblock = trust_sub.add_parser(
        "unblock", help="lift a block (purged material is not "
        "restored; a later sync can bring it back)"
    )
    trust_unblock.add_argument("curator_key")
    trust_export = trust_sub.add_parser(
        "export", help="publish this shelf's blocklist as a signed "
        "file other operators may choose to adopt")
    trust_export.add_argument("file")
    trust_export.add_argument("--name", default="",
                              help="short name for the list")
    trust_import = trust_sub.add_parser(
        "import", help="preview a signed blocklist file; blocks "
        "nothing until --apply (the signature proves who published "
        "it, not that its entries deserve blocking)")
    trust_import.add_argument("file")
    trust_import.add_argument("--apply", action="store_true",
                              help="actually block the listed keys "
                              "(your own key and the publisher's are "
                              "always skipped)")

    key_cmd = sub.add_parser(
        "key", help="your curator key's signed statements: revoke a "
        "leaked key or rotate to a successor; statements gossip on "
        "sync and in catalog bundles, so shelves that learn them "
        "refuse the dead key without anyone typing a blocklist entry"
    )
    key_sub = key_cmd.add_subparsers(dest="key_command", required=True)
    key_status = key_sub.add_parser(
        "status", help="show the revocation/rotation this shelf has "
        "learned for a curator key (default: your own)")
    key_status.add_argument("curator_key", nargs="?", default="")
    key_sub.add_parser(
        "list", help="list every revocation/rotation this shelf has learned")
    key_revoke = key_sub.add_parser(
        "revoke", help="sign a revocation of your own curator key "
        "(leaked or compromised): irreversible, shelves that learn "
        "it purge and refuse everything the key signed")
    key_revoke.add_argument(
        "--successor", default="", metavar="HEX",
        help="public key (64 hex) of the identity to follow instead")
    key_revoke.add_argument("--reason", default="",
                            help="short public reason, shown to readers")
    key_rotate = key_sub.add_parser(
        "rotate", help="sign a rotation from your curator key to a "
        "successor key: material already signed stays welcome, new "
        "material must come from the successor")
    key_rotate.add_argument("successor", metavar="HEX",
                            help="successor public key (64 hex)")
    key_rotate.add_argument("--reason", default="",
                            help="short public reason, shown to readers")

    collection_cmd = sub.add_parser(
        "collection", help="signed collections: publish a reading "
        "list, list the current version of each, and sign updates "
        "that followers of the series pick up on sync (old versions "
        "stay as history and can never roll a list back)"
    )
    collection_sub = collection_cmd.add_subparsers(
        dest="collection_command", required=True)
    collection_sub.add_parser(
        "list", help="list current collections (newest version of "
        "each series; forked series are flagged, not guessed)")
    collection_publish = collection_sub.add_parser(
        "publish", help="sign version 1 of a new collection series "
        "from work IDs already known or not")
    collection_publish.add_argument(
        "--name", dest="collection_name", required=True,
        help="collection name")
    collection_publish.add_argument("--description", default="")
    collection_publish.add_argument(
        "work_ids", nargs="*", metavar="WORK_ID",
        help="work IDs to list, in order")
    collection_update = collection_sub.add_parser(
        "update", help="sign the next version of your own collection "
        "(target: its series ID or any version's ID)")
    collection_update.add_argument("target")
    collection_update.add_argument(
        "--name", dest="collection_name", default=None,
        help="new name (default: keep)")
    collection_update.add_argument(
        "--description", default=None, help="new description (default: keep)")
    collection_update.add_argument(
        "--add", action="append", default=[], metavar="WORK_ID",
        help="add a work (repeatable)")
    collection_update.add_argument(
        "--remove", action="append", default=[], metavar="WORK_ID",
        help="remove a work (repeatable)")

    unpin = sub.add_parser(
        "unpin", help="stop preserving a work here: prune its chunks "
        "(shared chunks stay), keep the catalog record, and refuse to "
        "re-pin it on later syncs until 'allow'"
    )
    unpin.add_argument("work_id")

    allow = sub.add_parser(
        "allow", help="lift an earlier unpin so the next sync may pin "
        "the work again (fetches nothing by itself)"
    )
    allow.add_argument("work_id")

    sub.add_parser("list", help="list catalog records on this node")
    sub.add_parser("stats", help="show node statistics")

    health = sub.add_parser(
        "health",
        help="replication health: works with the fewest known copies "
        "first, so orphans can be adopted before they vanish. Counts "
        "this shelf plus sources seen serving verified chunks in the "
        "last 30 days; manifest claims are shown but never counted",
    )
    health.add_argument(
        "--min-copies", type=int, default=3,
        help="known copies a work should have (default 3)")
    health.add_argument(
        "--all", action="store_true",
        help="list every known work, not only orphans and at-risk ones")

    pledge = sub.add_parser(
        "pledge",
        help="preservation pledges: commit this shelf to keep a "
        "collection's works. While a pledge is active, sync pins "
        "its works even when the policy or an earlier unpin would "
        "refuse them, and unpin refuses them until the pledge is "
        "removed or expires. Local and unsigned: it binds this "
        "shelf, and proves nothing to anyone else",
    )
    pledge_sub = pledge.add_subparsers(dest="pledge_command", required=True)
    pledge_add = pledge_sub.add_parser(
        "add",
        help="pledge to keep a collection (follow ID "
        "cl1ser-...@<curator-key> tracks its current version; a "
        "version ID cl1col-... keeps that version only). The "
        "collection need not be on this shelf yet; the next sync "
        "does the fetching",
    )
    pledge_add.add_argument("target")
    pledge_add.add_argument(
        "--until", default=None, metavar="YYYY-MM-DD",
        help="pledge expiry date (default: no expiry; an expired "
        "pledge stops binding but stays listed)")
    pledge_add.add_argument(
        "--note", default="",
        help="short note to your future self (why this collection)")
    pledge_sub.add_parser(
        "list",
        help="list pledges and whether this shelf is keeping each: "
        "keeping / incomplete (works missing) / unknown (collection "
        "not seen yet) / forked / expired")
    pledge_remove = pledge_sub.add_parser(
        "remove",
        help="end a pledge (works already pinned stay pinned; the "
        "policy governs future syncs and unpin prunes)")
    pledge_remove.add_argument("target")

    sync = sub.add_parser(
        "sync",
        help="pull catalog and pinned works from peer node URLs "
        "(several at once: each chunk comes from whichever peer has it; "
        "works no peer completes stay pending and resume next sync)",
    )
    sync.add_argument("url", nargs="+")
    sync.add_argument(
        "--proxy", default=None, metavar="socks5://HOST:PORT",
        help="route every connection through this SOCKS5 proxy "
             "(e.g. an anonymity network's local client) instead of "
             "dialing peers directly; hostnames are resolved by the "
             "proxy, so .onion shelf addresses work, and if the "
             "proxy fails nothing is dialed directly",
    )

    sub.add_parser("peers", help="list peer announcements this node has learned")

    export_directory = sub.add_parser(
        "export-directory",
        help="publish the fresh peer announcements this node knows "
        "as a signed directory file others can import (a noticeboard "
        "signed by your curator key; your own announcement is left "
        "out unless --include-own, so publishing does not link your "
        "curator identity to your shelf's address)",
    )
    export_directory.add_argument("file")
    export_directory.add_argument(
        # dest must not shadow the global --name (the node's name).
        "--name", dest="directory_name", default="",
        help="directory name (default: '<node name> peer directory')")
    export_directory.add_argument(
        "--include-own", action="store_true",
        help="also list this node's own announcement (links your "
        "curator key to your shelf's address in the published file)")

    import_directory_cmd = sub.add_parser(
        "import-directory",
        help="learn peers from a signed directory file (publisher "
        "signature and every entry verified; nothing is dialed — "
        "sync-known stays your explicit next step)",
    )
    import_directory_cmd.add_argument("file")

    sync_known = sub.add_parser(
        "sync-known", help="sync from every known peer announcement"
    )
    sync_known.add_argument(
        "--allow-private",
        action="store_true",
        help="also dial loopback/private addresses (LAN volunteers)",
    )
    sync_known.add_argument(
        "--proxy", default=None, metavar="socks5://HOST:PORT",
        help="route every connection through this SOCKS5 proxy "
             "(e.g. an anonymity network's local client) instead of "
             "dialing peers directly; hostnames are resolved by the "
             "proxy, so .onion shelf addresses work, and if the "
             "proxy fails nothing is dialed directly",
    )

    announce_cmd = sub.add_parser(
        "announce",
        help="sign and store this node's own peer announcement so peers can find it",
    )
    announce_cmd.add_argument("address", help="public base URL of this node, e.g. http://host:8788")

    check = sub.add_parser(
        "check-address",
        help="diagnose whether an address can reach a shelf: classify "
        "it (loopback/private/carrier-NAT/public/DNS) and probe its "
        "/info. Dials only the address you type; check from another "
        "network for a verdict about the internet",
    )
    check.add_argument("address", help="base URL to check, e.g. http://host:8788")
    check.add_argument("--timeout", type=float, default=5.0,
                       help="seconds to wait for an answer (default 5)")

    map_cmd = sub.add_parser(
        "map-port",
        help="ask the home router (UPnP) to forward a port to this "
        "shelf for a bounded lease, so peers can reach it; prints "
        "the address to announce. Explicit action only: nothing "
        "maps a port on its own",
    )
    map_cmd.add_argument("--port", type=int, default=8788,
                         help="port this shelf serves on (default 8788)")
    map_cmd.add_argument("--external-port", type=int, default=None,
                         help="port peers dial (default: same as --port)")
    map_cmd.add_argument("--lease-minutes", type=int, default=60,
                         help="how long the mapping lasts, 1-1440 "
                         "minutes (default 60); re-run to renew")
    map_cmd.add_argument("--description-url", default="",
                         help="gateway device-description URL, if SSDP "
                         "discovery is blocked on your LAN")
    map_cmd.add_argument("--timeout", type=float, default=5.0,
                         help="seconds to wait for the gateway (default 5)")

    unmap_cmd = sub.add_parser(
        "unmap-port",
        help="remove the router (UPnP) forwarding for a port",
    )
    unmap_cmd.add_argument("--external-port", type=int, default=8788,
                           help="external port to unmap (default 8788)")
    unmap_cmd.add_argument("--description-url", default="",
                           help="gateway device-description URL, if SSDP "
                           "discovery is blocked on your LAN")
    unmap_cmd.add_argument("--timeout", type=float, default=5.0,
                           help="seconds to wait for the gateway (default 5)")

    read = sub.add_parser(
        "read",
        help="open the local reader (browse/search/read this shelf in a browser)",
    )
    read.add_argument("--host", default="127.0.0.1",
                      help="bind address (loopback by default; beyond loopback publishes held works)")
    read.add_argument("--port", type=int, default=8789)

    serve = sub.add_parser("serve", help="serve this node over HTTP for peers")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8788)
    serve.add_argument(
        "--no-rate-limit", action="store_true",
        help="serve without per-client/global request rate limits "
             "(trusted LAN only; a reachable shelf can otherwise be "
             "hammered at full speed)",
    )
    serve.add_argument(
        "--rate-limit-loopback", action="store_true",
        help="also rate-limit loopback clients (use when the shelf "
             "sits behind a reverse proxy on this machine, so remote "
             "clients do not all look like loopback)",
    )

    args = parser.parse_args(argv)
    data_dir = Path(args.data)
    if args.max_storage_mb is not None and args.max_storage_mb <= 0:
        print("--max-storage-mb must be positive", file=sys.stderr)
        return 1
    try:
        node = Node(
            name=args.name, path=data_dir,
            max_storage_bytes=(
                int(args.max_storage_mb * 1024**2)
                if args.max_storage_mb is not None else None
            ),
        )
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1

    if args.command == "add":
        path = Path(args.file)
        data = path.read_bytes()
        title, author, year = args.title, args.author, args.year
        language, isbn, doi = args.language, args.isbn, args.doi
        license_text = args.license
        tags = [t.strip() for t in args.tags.split(",") if t.strip()]
        if args.use_epub_metadata or args.use_pdf_metadata:
            kind = "EPUB" if args.use_epub_metadata else "PDF"
            extract = (extract_epub_metadata if args.use_epub_metadata
                       else extract_pdf_metadata)
            try:
                found = extract(data)
            except MetadataError as error:
                print(f"Refused {kind} metadata: {error}", file=sys.stderr)
                return 1
            # Explicit fields win; the file only fills gaps. Rights
            # text is copied verbatim into the license field, not
            # interpreted: check it before you sign the record.
            title = title or found.title
            author = author or found.author
            year = year if year is not None else found.year
            language = language or found.language
            isbn = isbn or found.isbn
            doi = doi or found.doi
            license_text = license_text or found.rights
            tags = tags or found.tags
            print(f"Metadata read from the {kind} (explicit options win):")
            for label, value in (
                ("title", found.title), ("author", found.author),
                ("year", found.year), ("language", found.language),
                ("isbn", found.isbn), ("doi", found.doi),
                ("rights", found.rights),
                ("tags", ", ".join(found.tags)),
            ):
                if value:
                    print(f"  {label}: {value}")
        if not title.strip():
            print("add needs --title, or --use-epub-metadata / "
                  "--use-pdf-metadata on a file that states one",
                  file=sys.stderr)
            return 1
        identity = _load_or_create_identity(data_dir)
        try:
            record = node.add_work(
                data,
                identity,
                title=title,
                author=author,
                year=year,
                language=language,
                edition=args.edition,
                isbn=isbn,
                doi=doi,
                license=license_text,
                provenance=args.provenance,
                tags=tags,
                format=path.suffix,
                edition_of=args.edition_of,
            )
        except ValueError as error:
            print(f"Refused: {error}", file=sys.stderr)
            return 1
        print(f"Added {record.title!r}")
        print(f"  work ID:  {record.work_id}")
        print(f"  record:   {record.record_id} by {record.curator_pseudonym}")
        print(f"  {record.size} bytes in {record.chunk_count} chunk(s), pinned on {node.name}")
        return 0

    if args.command == "add-many":
        try:
            plan = plan_bulk_import(
                args.folder,
                held_work_ids={wid for wid in node.pinned
                               if node.has_work(wid)},
                recursive=args.recursive, language=args.language,
                license=args.license, provenance=args.provenance,
                tags=[t.strip() for t in args.tags.split(",") if t.strip()],
            )
        except BulkError as error:
            print(f"Refused bulk import: {error}", file=sys.stderr)
            return 1
        for item in plan.ready:
            print(f"  add  {item.path.name}: {item.title!r}"
                  f"{f' — {item.author}' if item.author else ''}"
                  f" [{item.format}, title from {item.title_source}]"
                  f" license: {item.license or '(none stated)'}")
        for item in plan.skipped:
            print(f"  skip {item.path.name}: {item.reason}")
        print(f"Plan: {len(plan.ready)} to add "
              f"({plan.ready_bytes} bytes), {len(plan.skipped)} skipped.")
        if not args.apply:
            print("Dry run: nothing signed or pinned. Check titles and "
                  "licenses above, then re-run with --apply.")
            return 0
        if not plan.ready:
            print("Nothing to add.", file=sys.stderr)
            return 1
        identity = _load_or_create_identity(data_dir)
        report = apply_bulk_import(node, identity, plan)
        for path, reason in report.skipped:
            print(f"  skip {path.name}: {reason}")
        print(f"Bulk import: {report}. Records are signed by "
              f"{identity.pseudonym}; works are pinned on {node.name}.")
        return 0

    if args.command == "fetch-list":
        if args.timeout <= 0:
            print("--timeout must be positive", file=sys.stderr)
            return 1
        # Read at most cap+1 bytes, like import-catalog: the size
        # check must run before a giant file is loaded whole.
        with Path(args.file).open("rb") as handle:
            data = handle.read(MAX_LIST_BYTES + 1)
        try:
            plan = parse_fetch_list(
                data, allow_http=args.allow_http,
                allow_private=args.allow_private)
        except FetchListError as error:
            print(f"Refused fetch list: {error}", file=sys.stderr)
            return 1
        for entry in plan.ready:
            print(f"  fetch {entry.url}: "
                  f"{entry.title or '(title from file metadata)'!r}"
                  f"{f' — {entry.author}' if entry.author else ''}"
                  f" [{entry.format}]"
                  f" license: {entry.license or args.license or '(from file, or skipped)'}"
                  f"{' sha256-pinned' if entry.sha256 else ''}")
        for entry in plan.skipped:
            print(f"  skip {entry.url or '(no url)'}: {entry.problem}")
        print(f"Plan: {len(plan.ready)} to fetch, "
              f"{len(plan.skipped)} skipped.")
        if not args.apply:
            print("Dry run: nothing dialed, signed, or pinned. Check "
                  "the URLs and licenses above, then re-run with "
                  "--apply. Only fetch lists from curators you trust: "
                  "a DNS name can resolve inside your network even "
                  "when the address looks public.")
            return 0
        if not plan.ready:
            print("Nothing to fetch.", file=sys.stderr)
            return 1
        identity = _load_or_create_identity(data_dir)
        report = apply_fetch_list(
            node, identity, plan, language=args.language,
            license=args.license, provenance=args.provenance,
            tags=[t.strip() for t in args.tags.split(",") if t.strip()],
            allow_http=args.allow_http,
            allow_private=args.allow_private, timeout=args.timeout)
        for title, work_id in report.added:
            print(f"  added {title!r} {work_id}")
        for url, reason in report.skipped:
            print(f"  skip {url}: {reason}")
        for note in report.notes:
            print(f"  note: {note}")
        print(f"Fetch list: {report}. Records are signed by "
              f"{identity.pseudonym}; works are pinned on {node.name}.")
        return 0 if report.added else 1

    if args.command == "search":
        try:
            filters = SearchFilters(
                languages=tuple(args.language),
                formats=tuple(args.format), tags=tuple(args.tag),
                author=args.author, year_from=args.year_from,
                year_to=args.year_to, curator=args.curator,
                held_only=args.held_only)
        except ValueError as error:
            print(f"Invalid search filter: {error}", file=sys.stderr)
            return 2
        if args.limit <= 0:
            print("Invalid search filter: --limit must be positive",
                  file=sys.stderr)
            return 2
        if args.full_text and filters.active:
            print("Facet filters narrow the catalog search; "
                  "--full-text searches inside held works and does "
                  "not take them.", file=sys.stderr)
            return 2
        if not args.query and not filters.active and not args.full_text:
            print("Give a query, or facet filters to browse by "
                  "(--language/--format/--tag/--author/--year-from/"
                  "--year-to/--curator/--held-only).", file=sys.stderr)
            return 2

    if args.command == "search" and args.full_text:
        report = node.search_full_text(args.query, limit=args.limit)
        if not report.hits:
            print("No matches inside held works.")
        for hit in report.hits:
            record = hit.record
            where = f" ({hit.location})" if hit.location else ""
            print(f"{record.title} — {record.author or 'unknown author'}"
                  f" [{record.format or '?'}]{where}, "
                  f"{hit.occurrences} matching word(s)")
            print(f"  {record.work_id}")
            print(f"  {hit.snippet}")
        print(f"Searched {report.scanned} held work(s)"
              f"{f', skipped {report.skipped}' if report.skipped else ''}"
              f"{'; scan stopped at its cap, not every held work was '
              'searched' if report.truncated else ''}.")
        return 0

    if args.command == "search":
        results = node.search(args.query, limit=args.limit,
                              filters=filters)
        if not results:
            print("No matches in the local catalog.")
            return 0
        for record in results:
            held = "held here" if node.has_work(record.work_id) else "catalog only"
            print(f"{record.title} — {record.author or 'unknown author'}"
                  f"{f' ({record.year})' if record.year else ''} [{record.format or '?'}] ({held})")
            print(f"  {record.work_id}")
            print(f"  catalogued by {record.curator_pseudonym} "
                  f"({record.curator})")
        return 0

    if args.command == "get":
        try:
            data = node.get_work(args.work_id)
        except KeyError:
            print(f"This node does not hold {args.work_id}. Sync from a peer that pins it.", file=sys.stderr)
            return 1
        except IntegrityError as error:
            print(f"Integrity check failed, refusing to hand over the work: {error}", file=sys.stderr)
            return 1
        Path(args.out).write_bytes(data)
        print(f"Wrote {len(data)} verified bytes to {args.out}")
        return 0

    if args.command == "export-catalog":
        data = export_bundle(node)
        Path(args.file).write_bytes(data)
        print(f"Wrote catalog bundle ({len(data)} bytes) to {args.file}")
        print("It carries records, collections, manifests, and fresh peer "
              "announcements — no work bytes and no keys.")
        return 0

    if args.command == "import-catalog":
        # Read at most cap+1 bytes: a hostile or accidental giant file
        # must not be loaded whole before the size check runs.
        with Path(args.file).open("rb") as handle:
            data = handle.read(MAX_BUNDLE_BYTES + 1)
        try:
            report = import_bundle(node, data)
        except BundleError as error:
            print(f"Refused bundle: {error}", file=sys.stderr)
            return 1
        print(f"Import from {args.file}: {report}")
        print("Imported works are catalog-only until a sync fetches and "
              "verifies their chunks; imported peers are learned, not dialed.")
        return 0

    if args.command == "policy":
        if args.policy_command == "show":
            print(node.pin_policy.describe() if node.pin_policy
                  else "pin everything offered (no policy set)")
            if node.declined:
                print(f"declined works (unpinned, not re-pinned): "
                      f"{len(node.declined)}")
            return 0
        if args.policy_command == "clear":
            node.set_pin_policy(None)
            print("Policy cleared: sync pins everything offered. "
                  "Works already pinned stay pinned; unpin them "
                  "individually to prune.")
            return 0
        if args.max_work_mb < 0:
            print("--max-work-mb must not be negative", file=sys.stderr)
            return 1
        try:
            policy = PinPolicy(
                languages=args.language, tags=args.tag,
                formats=args.format, curators=args.curator,
                collections=args.collection,
                max_work_bytes=int(args.max_work_mb * 1024**2),
            )
        except ValueError as error:
            print(f"Refused policy: {error}", file=sys.stderr)
            return 1
        node.set_pin_policy(policy)
        print(f"Pinning policy: {policy.describe()}")
        print("Applies to future syncs; works already pinned stay "
              "pinned until you unpin them. Language/tag/format are "
              "curator-asserted metadata — pin by curator or "
              "collection when you need a filter nobody can fake.")
        return 0

    if args.command == "trust":
        if args.trust_command == "list":
            if not node.trust_list.blocked:
                print("No curator is blocked on this shelf.")
                return 0
            for key in sorted(node.trust_list.blocked):
                print(f"{pseudonym_for(key)}  {key}")
            return 0
        if args.trust_command == "export":
            identity = _load_or_create_identity(Path(args.data))
            try:
                blocklist = sign_blocklist(
                    identity, node.trust_list.blocked, name=args.name)
                Path(args.file).write_text(
                    json.dumps(blocklist.to_dict(), indent=1) + "\n",
                    encoding="utf-8")
            except (BlocklistError, OSError) as error:
                print(f"Refused: {error}", file=sys.stderr)
                return 1
            print(f"Wrote signed blocklist with "
                  f"{len(blocklist.blocked)} blocked key(s) to "
                  f"{args.file}, published by {identity.pseudonym} "
                  f"({identity.public_key_hex}).")
            print("Other operators adopt it only by previewing and "
                  "choosing to apply it; nothing auto-applies.")
            return 0
        if args.trust_command == "import":
            try:
                with open(args.file, "rb") as handle:
                    raw = handle.read(MAX_BLOCKLIST_BYTES + 1)
                blocklist = parse_blocklist(raw)
            except (BlocklistError, OSError) as error:
                print(f"Refused: {error}", file=sys.stderr)
                return 1
            own_key = ""
            key_file = Path(args.data) / "curator.key"
            if key_file.exists():
                try:
                    own_key = Identity.from_private_hex(
                        key_file.read_text(encoding="utf-8").strip()
                    ).public_key_hex
                except (OSError, ValueError):
                    own_key = ""
            new_keys = [k for k in blocklist.blocked
                        if not node.trust_list.is_blocked(k)
                        and k != own_key and k != blocklist.publisher]
            print(f"Blocklist"
                  f"{' ' + repr(_printable(blocklist.name)) if blocklist.name else ''} "
                  f"published by {pseudonym_for(blocklist.publisher)} "
                  f"({blocklist.publisher}), issued_at="
                  f"{blocklist.issued_at}: {len(blocklist.blocked)} "
                  f"key(s), {len(new_keys)} new to this shelf.")
            print("The signature proves who published this list, not "
                  "that its entries deserve blocking. Adopt it only "
                  "if you trust the publisher's judgement.")
            if not args.apply:
                print("Preview only: nothing blocked. Re-run with "
                      "--apply to block the listed keys (your own key "
                      "and the publisher's are always skipped).")
                return 0
            report = node.apply_blocklist(blocklist, own_key=own_key)
            print(f"Applied: blocked {report['newly_blocked']} new "
                  f"key(s) ({report['already_blocked']} already "
                  f"blocked, {report['skipped_own']} own skipped, "
                  f"{report['skipped_publisher']} publisher skipped); "
                  f"purged {report['records_purged']} record(s) and "
                  f"{report['collections_purged']} collection(s).")
            print("Works already pinned stay pinned. Undo any entry "
                  "with 'trust unblock <key>'.")
            return 0
        try:
            key = normalize_curator_key(args.curator_key)
        except ValueError as error:
            print(f"Refused: {error}", file=sys.stderr)
            return 1
        if args.trust_command == "block":
            key_file = Path(args.data) / "curator.key"
            if key_file.exists():
                try:
                    own = Identity.from_private_hex(
                        key_file.read_text(encoding="utf-8").strip())
                except (OSError, ValueError):
                    own = None
                if own is not None and own.public_key_hex == key:
                    print("Refused: that is this shelf's own curator "
                          "key. Blocking it would purge your own "
                          "records; rotate the key instead if it is "
                          "compromised.", file=sys.stderr)
                    return 1
            report = node.block_curator(key)
            print(f"Blocked {pseudonym_for(key)} ({key}) on this shelf: "
                  f"purged {report['records_purged']} record(s) and "
                  f"{report['collections_purged']} collection(s), "
                  f"dropped {report['pending_dropped']} pending "
                  f"partial(s) freeing {report['bytes_freed']} bytes.")
            print("Later syncs and bundle imports refuse their material. "
                  "Works already pinned stay pinned (unpin to prune); "
                  "other curators' records are untouched. This blocks "
                  "a key on this shelf only — a spammer can mint a "
                  "new key.")
            return 0
        if node.unblock_curator(key):
            print(f"Unblocked {pseudonym_for(key)} ({key}). Purged "
                  f"material is not restored; a later sync can bring "
                  f"it back.")
        else:
            print(f"{pseudonym_for(key)} ({key}) was not blocked; "
                  f"nothing changed.")
        return 0

    if args.command == "key":
        def describe(statement) -> None:
            verb = "REVOKED" if statement.kind == KIND_REVOKE else "rotated away"
            print(f"{statement.curator_pseudonym} ({statement.curator}) "
                  f"is {verb} (statement issued_at={statement.issued_at}).")
            if statement.successor:
                print(f"  Follow instead: {statement.successor_pseudonym} "
                      f"({statement.successor})")
            if statement.reason:
                print(f"  Reason given: {_printable(statement.reason)}")

        if args.key_command == "list":
            if not node.key_statements:
                print("This shelf has learned no key revocations or rotations.")
                return 0
            for statement in sorted(node.key_statements.values(),
                                    key=lambda s: s.curator):
                describe(statement)
            return 0
        if args.key_command == "status":
            if args.curator_key:
                try:
                    key = normalize_curator_key(args.curator_key)
                except ValueError as error:
                    print(f"Refused: {error}", file=sys.stderr)
                    return 1
            else:
                key_file = data_dir / "curator.key"
                if not key_file.exists():
                    print("No curator key yet on this shelf (one is "
                          "created when you first add a work), so there "
                          "is no own key to report. Pass a curator key "
                          "to check someone else's, or 'key list'.")
                    return 0
                try:
                    key = Identity.from_private_hex(
                        key_file.read_text(encoding="utf-8").strip()
                    ).public_key_hex
                except (OSError, ValueError) as error:
                    print(f"Refused: cannot read curator.key: {error}",
                          file=sys.stderr)
                    return 1
            statement = node.key_statement_for(key)
            if statement is None:
                print(f"{pseudonym_for(key)} ({key}): no revocation or "
                      "rotation learned on this shelf. That means "
                      "nothing is known here, not that the key is safe.")
            else:
                describe(statement)
            return 0
        # revoke / rotate sign with the existing curator key; never
        # mint a fresh key just to kill it.
        key_file = data_dir / "curator.key"
        if not key_file.exists():
            print("Refused: no curator.key in the data directory, so "
                  "there is no curator identity to revoke or rotate.",
                  file=sys.stderr)
            return 1
        try:
            identity = Identity.from_private_hex(
                key_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError) as error:
            print(f"Refused: cannot read curator.key: {error}", file=sys.stderr)
            return 1
        if len(args.reason) > MAX_REASON_LENGTH:
            print(f"Refused: --reason is over {MAX_REASON_LENGTH} characters.",
                  file=sys.stderr)
            return 1
        successor = ""
        if args.successor:
            try:
                successor = normalize_curator_key(args.successor)
            except ValueError as error:
                print(f"Refused: successor {error}", file=sys.stderr)
                return 1
            if successor == identity.public_key_hex:
                print("Refused: the successor is this same key.",
                      file=sys.stderr)
                return 1
        if args.key_command == "revoke":
            statement = revoke_statement(
                identity, successor=successor, reason=args.reason)
        else:
            statement = rotate_statement(
                identity, successor, reason=args.reason)
        report = node.add_key_statement(statement)
        if not report["accepted"]:
            held = node.key_statement_for(identity.public_key_hex)
            if held is not None and held.kind == KIND_REVOKE \
                    and args.key_command == "rotate":
                print("Refused: this key is already revoked, and "
                      "revocation is terminal — it cannot be rotated "
                      "back to life. Publish under the successor key "
                      "and announce it where your readers will see it.",
                      file=sys.stderr)
            else:
                print("Refused: the statement did not supersede the "
                      "one this shelf already holds; nothing changed.",
                      file=sys.stderr)
            return 1
        describe(statement)
        print(f"Purged here: {report['records_purged']} record(s), "
              f"{report['collections_purged']} collection(s), "
              f"{report['pending_dropped']} pending partial(s). "
              "Works already pinned stay pinned.")
        print("The statement gossips on sync and travels in catalog "
              "bundles; shelves that learn it apply it without anyone "
              "typing a blocklist entry. Shelves that never sync with "
              "one that learned it will not know — spread it (sync, "
              "export-catalog) if the key leaked.")
        if args.key_command == "revoke":
            print("Revocation is irreversible. Do not sign with this "
                  "key again; 'add' now refuses it on this shelf.")
        else:
            print("New records must be signed by the successor: put "
                  "its private key in curator.key (keep the old key "
                  "backed up offline — you may still need it to "
                  "revoke the old key outright).")
        return 0

    if args.command == "collection":
        if args.collection_command == "list":
            currents = sorted(
                node.current_collections(),
                key=lambda c: c.name.lower())
            for collection in currents:
                version = (f"v{collection.version}"
                           if collection.series else "unversioned")
                print(f"{_printable(collection.name)} ({version}, "
                      f"{len(collection.work_ids)} work(s), by "
                      f"{collection.curator_pseudonym})")
                if collection.series:
                    print(f"  series: {collection.series}")
                    print(f"  follow: {collection.follow_id}  "
                          f"(put this in 'policy set --collection')")
                print(f"  version id: {collection.collection_id}")
            for leaders in node.collection_forks():
                print(f"FORKED: {_printable(leaders[0].name)} series "
                      f"{leaders[0].series} has {len(leaders)} "
                      f"different signed v{leaders[0].version} "
                      "collections; none counts as current until the "
                      "curator publishes a new series.")
                for leader in leaders:
                    print(f"  fork: {leader.collection_id} "
                          f"({len(leader.work_ids)} work(s))")
            if not currents and not node.collection_forks():
                print("No collections on this shelf yet.")
            return 0
        if args.collection_command == "publish":
            identity = _load_or_create_identity(data_dir)
            try:
                collection = node.publish_collection(
                    identity, args.collection_name, args.work_ids,
                    description=args.description)
            except ValueError as error:
                print(str(error), file=sys.stderr)
                return 1
            print(f"Published {_printable(collection.name)!r} v1 "
                  f"({len(collection.work_ids)} work(s)) by "
                  f"{collection.curator_pseudonym}.")
            print(f"  series: {collection.series}")
            print(f"  follow: {collection.follow_id}")
            print(f"  version id: {collection.collection_id}")
            print("Share the follow ID: followers who pin it in "
                  "'policy set --collection' get your updates on sync. "
                  "It names your key as well as the series, so a copy "
                  "of the series under another key cannot hijack them.")
            return 0
        # update: needs the existing curator key that signed it;
        # creating a fresh key here could only fail as not-the-owner.
        key_file = data_dir / "curator.key"
        if not key_file.exists():
            print("No curator key in this data directory, so there "
                  "is no collection of yours here to update.",
                  file=sys.stderr)
            return 1
        identity = Identity.from_private_hex(
            key_file.read_text(encoding="utf-8").strip())
        if (args.collection_name is None and args.description is None
                and not args.add and not args.remove):
            print("Nothing to change: pass --add/--remove work IDs, "
                  "--name, or --description.", file=sys.stderr)
            return 1
        try:
            collection = node.update_collection(
                identity, args.target, add=args.add,
                remove=args.remove, name=args.collection_name,
                description=args.description)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 1
        print(f"Updated {_printable(collection.name)!r} to "
              f"v{collection.version} "
              f"({len(collection.work_ids)} work(s)).")
        print(f"  series: {collection.series}")
        print(f"  version id: {collection.collection_id}")
        print(f"  replaces: {collection.previous}")
        return 0

    if args.command == "unpin":
        try:
            report = node.unpin(args.work_id)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 1
        print(f"Unpinned {args.work_id}: freed {report['bytes_freed']} "
              f"bytes in {report['chunks_removed']} chunk(s). The "
              f"catalog record stays; later syncs will not re-pin it "
              f"until you run 'allow {args.work_id}'.")
        return 0

    if args.command == "allow":
        if node.allow_work(args.work_id):
            print(f"{args.work_id} may be pinned again on the next sync.")
        else:
            print(f"{args.work_id} was not declined; nothing changed.")
        return 0

    if args.command == "list":
        if not node.records:
            print("Catalog is empty. Add a work or sync from a peer.")
            return 0
        for record in sorted(node.records.values(), key=lambda r: r.title.lower()):
            print(f"{record.title} — {record.author or 'unknown author'}  "
                  f"{record.work_id}  by {record.curator_pseudonym}")
        return 0

    if args.command == "stats":
        for key, value in node.stats().items():
            print(f"{key}: {value}")
        return 0

    if args.command == "pledge":
        if args.pledge_command == "add":
            until = None
            if args.until is not None:
                try:
                    until = _until_timestamp(args.until)
                except ValueError:
                    print("--until must be a date like 2027-01-01",
                          file=sys.stderr)
                    return 1
            try:
                result = node.pledge_collection(
                    args.target, until=until, note=args.note)
            except ValueError as error:
                print(str(error), file=sys.stderr)
                return 1
            pledge = result["pledge"]
            verb = "Renewed pledge" if result["renewed"] else "Pledged"
            expiry = (f"until {_date_of(pledge.until)}"
                      if pledge.until else "with no expiry")
            print(f"{verb}: this shelf will keep the works of "
                  f"{pledge.target} {expiry}.")
            print("Sync pins them even when the policy or an earlier "
                  "unpin would refuse them, and unpin refuses them "
                  "while the pledge is active. Nothing was fetched "
                  "yet — run sync from a shelf that holds the "
                  "collection. 'pledge list' shows whether the "
                  "pledge is being kept.")
            return 0
        if args.pledge_command == "remove":
            if node.remove_pledge(args.target):
                print(f"Pledge removed for {args.target.strip().lower()}. "
                      "Works already pinned stay pinned; the policy "
                      "governs future syncs and unpin prunes.")
            else:
                print(f"No pledge for {args.target}; nothing changed.")
            return 0
        rows = node.pledge_status()
        if not rows:
            print("No preservation pledges on this shelf. "
                  "'pledge add <follow-id>' commits it to keep a "
                  "collection's works.")
            return 0
        for row in rows:
            name = _printable(row["collection_name"]) or "(collection not seen yet)"
            expiry = (f"until {_date_of(row['until'])}"
                      if row["until"] else "no expiry")
            print(f"{row['state']}: {name} — pledged "
                  f"{_date_of(row['pledged_at'])}, {expiry}"
                  f"{'; ' + _printable(row['note']) if row['note'] else ''}")
            print(f"  {row['target']}")
            if row["state"] in ("keeping", "incomplete", "expired"):
                print(f"  {row['held']}/{row['works']} work(s) held here"
                      f"{', ' + str(row['pending']) + ' pending' if row['pending'] else ''}"
                      f"{', ' + str(row['missing']) + ' missing' if row['missing'] else ''}"
                      f"; fewest known copies of any listed work: "
                      f"{row['min_known_copies']}")
            if row["state"] == "incomplete":
                print("  sync from a shelf that holds the missing "
                      "works to keep this pledge")
            elif row["state"] == "unknown":
                print("  this shelf has not seen that collection yet; "
                      "sync from a shelf that has it")
            elif row["state"] == "forked":
                print("  the series' newest version is forked, so the "
                      "pledge selects nothing until the curator "
                      "publishes a new series")
            elif row["state"] == "expired":
                print("  expired: it no longer binds this shelf; "
                      "pledge again to renew")
        return 0

    if args.command == "health":
        if args.min_copies < 1:
            print("--min-copies must be at least 1", file=sys.stderr)
            return 1
        rows = node.replication_health(min_copies=args.min_copies)
        shown = rows if args.all else [
            row for row in rows if row["status"] != "ok"]
        for row in shown:
            where = "held here" if row["held_here"] else (
                "pending here" if row["pending_here"] else "not held here")
            print(f"{row['status']}: {_printable(row['title']) or '(untitled)'}"
                  f" — {row['known_copies']} known "
                  f"cop{'y' if row['known_copies'] == 1 else 'ies'}"
                  f" ({where}; served by "
                  f"{len(row['served_holders'])} source(s), claimed by "
                  f"{len(row['claimed_holders'])} more)")
            print(f"  {row['work_id']}"
                  f"{'  (pledged here)' if row['pledged_here'] else ''}")
            if row["status"] == "orphan" and not row["declined_here"]:
                print("  adopt it: sync from a shelf that holds it, or "
                      "ask one to pin it — no known copy survives if "
                      "the shelves that have it go away")
            elif row["status"] == "at-risk" and row["held_here"]:
                print("  keep pinning it, and ask another shelf to "
                      "pin it too")
        orphans = sum(1 for row in rows if row["status"] == "orphan")
        at_risk = sum(1 for row in rows if row["status"] == "at-risk")
        print(f"Health: {len(rows)} known work(s), {orphans} orphan(s), "
              f"{at_risk} at risk (below {args.min_copies} known copies).")
        for pledge_row in node.pledge_status():
            if pledge_row["state"] == "keeping":
                continue
            print(f"Pledge {pledge_row['state']}: "
                  f"{_printable(pledge_row['collection_name']) or pledge_row['target']}"
                  f" ({pledge_row['held']}/{pledge_row['works']} held) "
                  "— see 'pledge list'.")
        print("Counts are sources this shelf has seen serving verified "
              "chunks in the last 30 days, plus itself — not proven "
              "independent nodes, and shelves never met are invisible. "
              "Syncing refreshes what this shelf knows.")
        return 0

    if args.command == "sync":
        proxy = _checked_proxy(args.proxy)
        if proxy is False:
            return 1
        if proxy is not None:
            print(f"Syncing through SOCKS5 proxy {proxy}; peers see "
                  "the proxy's network, not this address, and a proxy "
                  "failure dials nothing directly.")
        report = node.sync_from_urls(args.url, proxy=proxy)
        print(f"Sync from {', '.join(args.url)}: {report}")
        return 0

    if args.command == "peers":
        peers = node.known_peers()
        if not peers:
            print("No known peers yet. Sync from a peer or read a directory to learn some.")
            return 0
        for peer in peers:
            print(f"{peer.name} ({peer.pseudonym}) -> {', '.join(peer.addresses)}")
        return 0

    if args.command == "export-directory":
        peers = [peer for peer in node.known_peers() if peer.verify()]
        own_key = ""
        node_key_file = data_dir / "node.key"
        if node_key_file.exists():
            try:
                own_key = Identity.from_private_hex(
                    node_key_file.read_text(encoding="utf-8").strip()
                ).public_key_hex
            except ValueError:
                own_key = ""
        own = [peer for peer in peers if peer.node_key == own_key] if own_key else []
        if own and not args.include_own:
            peers = [peer for peer in peers if peer.node_key != own_key]
        if not peers:
            print("No fresh peer announcements to publish. Sync from a "
                  "peer or import a directory first"
                  + (" (your own announcement is excluded; pass "
                     "--include-own to list it)." if own else "."),
                  file=sys.stderr)
            return 1
        name = args.directory_name.strip() or f"{node.name} peer directory"
        if len(name) > 500:
            print("Directory name is too long (500 characters max).",
                  file=sys.stderr)
            return 1
        identity = _load_or_create_identity(data_dir)
        directory = publish_directory(identity, name, peers)
        data = serialize_directory(directory)
        Path(args.file).write_bytes(data)
        print(f"Wrote peer directory {_printable(name)!r} "
              f"({len(peers)} announcement(s), {len(data)} bytes) "
              f"to {args.file}")
        print(f"  directory: {directory.directory_id} "
              f"by {directory.publisher_pseudonym}")
        if own and not args.include_own:
            print("Your own announcement was left out, so this file "
                  "does not link your curator key to your shelf's "
                  "address (--include-own lists it).")
        if own and args.include_own:
            print("Warning: this file lists your own announcement "
                  "under your curator key, linking that identity to "
                  "your shelf's address for anyone who reads it.")
        print("Anyone can import it to learn these peers; entries "
              "expire with their announcements, so re-export to "
              "stay current. You vouch for the list, not for the "
              "shelves: each announcement still verifies on its own.")
        return 0

    if args.command == "import-directory":
        # Read at most cap+1 bytes, like import-catalog: the size
        # check must run before a giant file is loaded whole.
        with Path(args.file).open("rb") as handle:
            data = handle.read(MAX_DIRECTORY_BYTES + 1)
        try:
            report = import_directory(node, data)
        except DirectoryError as error:
            print(f"Refused directory: {error}", file=sys.stderr)
            return 1
        directory = report.directory
        print(f"Directory {_printable(directory.name)!r} "
              f"by {directory.publisher_pseudonym} "
              f"({directory.directory_id})")
        print(f"Import from {args.file}: {report}")
        print("Imported peers are learned, not dialed. Run 'peers' "
              "to see them and 'sync-known' to sync; it refuses "
              "loopback/private addresses unless you pass "
              "--allow-private. A publisher can list shelves that "
              "do not exist or are not honest — only import "
              "directories from publishers whose judgement you mean "
              "to use.")
        return 0

    if args.command == "sync-known":
        proxy = _checked_proxy(args.proxy)
        if proxy is False:
            return 1
        if proxy is not None:
            print(f"Syncing through SOCKS5 proxy {proxy}; peers see "
                  "the proxy's network, not this address, and a proxy "
                  "failure dials nothing directly.")
        report = node.sync_from_known_peers(
            allow_private=args.allow_private, proxy=proxy)
        print(f"Sync from known peers: {report}")
        return 0

    if args.command == "announce":
        if not is_valid_peer_address(args.address):
            print(f"Not a valid peer address: {args.address}", file=sys.stderr)
            return 1
        # A separate node key, never the curator key: announcing links
        # a key to a reachable address, and that must not also link it
        # to everything the curator has published.
        identity = _load_or_create_identity(data_dir, "node.key", "node")
        announcement = announce(identity, node.name, [args.address])
        if not node.add_peer_announcement(announcement):
            print("Announcement refused (already announced more recently?).", file=sys.stderr)
            return 1
        print(f"Announced {node.name} ({announcement.pseudonym}) at {args.address}")
        print("Peers that sync with you will learn this announcement and pass it on.")
        for warning in assess_address(args.address).warnings:
            print(f"Warning: this address is {warning}.")
        if not assess_address(args.address).dialed_by_default:
            print("sync-known skips such addresses by default; only "
                  "LAN peers using --allow-private would dial it.")
        print(f"Verify it answers with: check-address {args.address} "
              "(from another network, for an internet verdict).")
        return 0

    if args.command == "check-address":
        if args.timeout <= 0:
            print("--timeout must be positive", file=sys.stderr)
            return 1
        result = probe_address(args.address, timeout=args.timeout)
        print(f"{args.address}: {result.assessment.kind}")
        for warning in result.assessment.warnings:
            print(f"  warning: {warning}")
        print(f"  probe: {result.detail}"
              f"{f' ({result.shelf_name!r}, {result.protocol})' if result.is_shelf else ''}")
        print("  note: probing from this machine or LAN cannot prove "
              "the address works from the internet (a LAN route may "
              "answer where the internet cannot, and routers often "
              "refuse to hairpin a public address back inside). "
              "Check from another network for that verdict. Behind "
              "a home router, 'map-port' asks it (UPnP) to forward "
              "the port; an unreachable shelf can still pull from "
              "reachable peers.")
        return 0 if result.is_shelf else 1

    if args.command in ("map-port", "unmap-port"):
        if args.timeout <= 0:
            print("--timeout must be positive", file=sys.stderr)
            return 1
        try:
            gateway = (
                gateway_from_description(args.description_url,
                                         timeout=args.timeout)
                if args.description_url else None)
            if args.command == "unmap-port":
                gateway = unmap_port(args.external_port, gateway=gateway,
                                     timeout=args.timeout)
                print(f"Removed the TCP mapping for external port "
                      f"{args.external_port} on gateway {gateway.host}. "
                      "Peers can no longer reach this shelf through it.")
                return 0
            mapping = map_port(
                internal_port=args.port,
                external_port=args.external_port,
                lease_seconds=args.lease_minutes * 60,
                gateway=gateway, timeout=args.timeout)
        except PortMapError as error:
            print(f"Port mapping refused: {error}", file=sys.stderr)
            return 1
        print(f"Mapped {mapping.announce_address} -> "
              f"{mapping.internal_host}:{mapping.internal_port} "
              f"on gateway {mapping.gateway_host}, for "
              f"{mapping.lease_seconds // 60} minute(s).")
        for warning in mapping.warnings:
            print(f"Warning: {warning}. The mapping exists, but "
                  "announcing this address will not make internet "
                  "peers reach the shelf.")
        print("Serve with --host 0.0.0.0 so the forwarded port "
              "reaches the shelf, then announce the address above:")
        print(f"  announce {mapping.announce_address}")
        print("The mapping expires on its own; re-run map-port to "
              "renew, unmap-port to remove it now. While it lasts, "
              "anyone on the internet can reach the shelf's sync "
              "port — that is what being a reachable shelf means. "
              "Verify from another network with check-address.")
        return 0

    if args.command == "read":
        serve_reader(node, host=args.host, port=args.port)
        return 0

    if args.command == "serve":
        if args.no_rate_limit and args.rate_limit_loopback:
            print("--no-rate-limit and --rate-limit-loopback conflict",
                  file=sys.stderr)
            return 1
        if args.host in ("127.0.0.1", "localhost", "::1"):
            print("Note: bound to loopback, so only this machine can "
                  "sync from this shelf. For peers elsewhere, serve "
                  "with --host 0.0.0.0 and forward the port "
                  "(map-port asks the router via UPnP), then verify "
                  "with check-address from another network.",
                  flush=True)
        node.serve(
            host=args.host, port=args.port,
            rate_limiter=(
                False if args.no_rate_limit
                else RateLimiter(exempt_loopback=not args.rate_limit_loopback)
            ),
        )
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
