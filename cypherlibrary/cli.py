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
import sys
from pathlib import Path

from .identity import Identity
from .node import Node
from .peers import announce, is_valid_peer_address
from .reader import serve_reader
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cypherlibrary", description="CypherLibrary — a library no one can burn.")
    parser.add_argument("--data", default="./cypherlibrary-data", help="node data directory")
    parser.add_argument("--name", default="my-shelf", help="node name")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="add a work (PDF/EPUB/TXT/MD/...) with catalog metadata")
    add.add_argument("file")
    add.add_argument("--title", required=True)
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

    search = sub.add_parser("search", help="search the local catalog")
    search.add_argument("query")

    get = sub.add_parser("get", help="retrieve and verify a work by ID")
    get.add_argument("work_id")
    get.add_argument("--out", required=True)

    sub.add_parser("list", help="list catalog records on this node")
    sub.add_parser("stats", help="show node statistics")

    sync = sub.add_parser("sync", help="pull catalog and pinned works from a peer node URL")
    sync.add_argument("url")

    sub.add_parser("peers", help="list peer announcements this node has learned")

    sync_known = sub.add_parser(
        "sync-known", help="sync from every known peer announcement"
    )
    sync_known.add_argument(
        "--allow-private",
        action="store_true",
        help="also dial loopback/private addresses (LAN volunteers)",
    )

    announce_cmd = sub.add_parser(
        "announce",
        help="sign and store this node's own peer announcement so peers can find it",
    )
    announce_cmd.add_argument("address", help="public base URL of this node, e.g. http://host:8788")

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

    args = parser.parse_args(argv)
    data_dir = Path(args.data)
    node = Node(name=args.name, path=data_dir)

    if args.command == "add":
        path = Path(args.file)
        data = path.read_bytes()
        identity = _load_or_create_identity(data_dir)
        record = node.add_work(
            data,
            identity,
            title=args.title,
            author=args.author,
            year=args.year,
            language=args.language,
            edition=args.edition,
            isbn=args.isbn,
            doi=args.doi,
            license=args.license,
            provenance=args.provenance,
            tags=[t.strip() for t in args.tags.split(",") if t.strip()],
            format=path.suffix,
            edition_of=args.edition_of,
        )
        print(f"Added {record.title!r}")
        print(f"  work ID:  {record.work_id}")
        print(f"  record:   {record.record_id} by {record.curator_pseudonym}")
        print(f"  {record.size} bytes in {record.chunk_count} chunk(s), pinned on {node.name}")
        return 0

    if args.command == "search":
        results = node.search(args.query)
        if not results:
            print("No matches in the local catalog.")
            return 0
        for record in results:
            held = "held here" if node.has_work(record.work_id) else "catalog only"
            print(f"{record.title} — {record.author or 'unknown author'}"
                  f"{f' ({record.year})' if record.year else ''} [{record.format or '?'}] ({held})")
            print(f"  {record.work_id}")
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

    if args.command == "list":
        if not node.records:
            print("Catalog is empty. Add a work or sync from a peer.")
            return 0
        for record in sorted(node.records.values(), key=lambda r: r.title.lower()):
            print(f"{record.title} — {record.author or 'unknown author'}  {record.work_id}")
        return 0

    if args.command == "stats":
        for key, value in node.stats().items():
            print(f"{key}: {value}")
        return 0

    if args.command == "sync":
        report = node.sync_from_url(args.url)
        print(f"Sync from {args.url}: {report}")
        return 0

    if args.command == "peers":
        peers = node.known_peers()
        if not peers:
            print("No known peers yet. Sync from a peer or read a directory to learn some.")
            return 0
        for peer in peers:
            print(f"{peer.name} ({peer.pseudonym}) -> {', '.join(peer.addresses)}")
        return 0

    if args.command == "sync-known":
        report = node.sync_from_known_peers(allow_private=args.allow_private)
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
        return 0

    if args.command == "read":
        serve_reader(node, host=args.host, port=args.port)
        return 0

    if args.command == "serve":
        node.serve(host=args.host, port=args.port)
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
