# CypherLibrary — The Uncensorable Library

**A library no one can burn.**

Books disappear in ordinary ways: a publisher folds, a platform delists
a title, a server is seized, a country bans a work, a file rots on the
one disk that held it. CypherLibrary is a library with no building and
no owner. Every work is identified by the fingerprint of its content,
described in a catalog that volunteers replicate, and stored in pieces
on the shelves of whoever chooses to keep it. Take down one shelf and
the work is still on the others. There is no central switch to flip,
because there is no centre.

> **A library is not a place. It is a promise that copies exist,
> and a way to prove they are real.**

No company. No central server. No accounts. Just hashes, signatures,
and volunteers.

- 📜 **[Read the Manifesto](docs/MANIFESTO.md)** — why this exists.
- 📐 **[Protocol Spec](docs/SPEC.md)** — works, chunks, catalog, collections, sync.
- 🕶️ **[Threat Model](docs/THREAT_MODEL.md)** — what this resists, and honest limits.
- 🗺️ **[Roadmap](ROADMAP.md)** — what v0.2, v0.3, and v1.0 add.

## How it works — in 3 steps

1. **Add a work.** A book or document (PDF, EPUB, TXT, MD, any file) is
   split into verifiable chunks and named by its content hash
   (`cl1-<sha256>`). The same file always gets the same name, on every
   node, so duplicates merge automatically.
2. **Catalogue it.** A signed catalog record describes the work —
   title, author, year, language, edition, ISBN/DOI when present,
   license and rights, provenance, tags. The signature is a local key,
   not an account: readers follow curators by pseudonym, and anyone
   may publish a competing or corrected record for the same work.
3. **Volunteers keep copies.** Nodes gossip the catalog to each other
   and pin the works or collections they choose to preserve. Readers
   search their local copy of the catalog — no search server — and
   retrieve a work from any node that holds it, verifying every chunk
   against its hash before a single page is handed over.

```text
curator (key only) ──add + sign──► volunteer node ──gossip──► volunteer nodes
                                                                │
reader ◄── verified work ───────────────────────────────────────┘
```

## The honest limit

"Uncensorable" is a direction, not a spell. **If no node keeps a work,
it disappears.** What this design removes is the single point of
removal: no office to raid, no account to ban, no server whose seizure
erases the collection, no global delete switch. Each volunteer chooses
what their own node hosts; nobody can be forced to keep a work, and
nobody can stop others from keeping it. A work survives exactly as
long as at least one person, somewhere, keeps a copy — the design just
makes keeping copies cheap, verifiable, and hard to stamp out.

## Try it (under 5 minutes)

Requires Python 3.10+.

```bash
# from a checkout of this project:
python -m venv .venv && .venv/bin/pip install -r requirements.txt

# 1. Run the tests and the end-to-end demo
.venv/bin/python -m pytest tests/ -v
.venv/bin/python scripts/demo.py

# 2. Start your own shelf and add a work
.venv/bin/python -m cypherlibrary.cli --data ./shelf add book.pdf \
    --title "Some Title" --author "Some Author" --year 1911 \
    --language en --license "Public domain" --tags "classics,history"

# 3. Search the local catalog and retrieve a verified copy
.venv/bin/python -m cypherlibrary.cli --data ./shelf search "some title"
.venv/bin/python -m cypherlibrary.cli --data ./shelf get cl1-<hash> --out book.pdf

# 4. Read your shelf in a browser (local only, works offline)
.venv/bin/python -m cypherlibrary.cli --data ./shelf read
#    then open http://127.0.0.1:8789 — browse, search, open TXT/MD in
#    place, download verified PDF/EPUB for your local reader app

# 5. Serve your shelf so peers can sync from it, or pull from a peer
.venv/bin/python scripts/run_node.py --data ./shelf --port 8788
.venv/bin/python -m cypherlibrary.cli --data ./other sync http://<peer-host>:8788
```

The demo proves the core promise in one run:

```text
1. A curator adds a work to one volunteer node (signed record + collection)
2. The work replicates to 3 nodes (gossip sync)
3. Origin node goes offline
4. A reader searches locally and retrieves the intact, verified work
5. A late-joining node that never saw the origin serves the work
6. A tampered chunk is rejected — the forgery never reaches the reader

DEMO PASSED
The work outlived its origin node, and a forgery was refused.
```

## What v0.1 is — and is not

| v0.1 has | v0.1 does NOT have |
| -------- | ------------------ |
| Content-addressed works (`cl1-<sha256>`), chunking, Merkle-root manifests, tamper rejection | A polished installable reader app — the local web reader below is a first slice |
| Signed catalog records (full bibliographic metadata, rights, provenance) and signed curator collections | Parsing of PDF/EPUB internals — files are opaque bytes plus metadata |
| Volunteer nodes with pinning policy, on-disk persistence, gossip sync in-process and over HTTP | NAT traversal or anonymity transport |
| Local search over the replicated catalog (title/author/tags/metadata, accent-insensitive) | Full-text search inside works |
| Edition linking, deduplication by hash, CLI (add/search/get/list/stats/sync/serve) | Replication incentives, storage proofs, or a public network |
| Hostile-peer ingest hardening: structural validation, staged verified assembly before pinning, size caps, optional disk budget ([adversarial review](docs/ADVERSARIAL_REVIEW.md)) | Curator trust lists or spam filtering beyond ingest caps |
| Peer discovery without a central registry: signed, expiring peer announcements gossiped between shelves, signed peer directories readers choose, `announce`/`peers`/`sync-known` CLI | A public network or volunteers yet — discovery is proven between test nodes, not a living network |
| A local reader (first v0.2 slice): browse/search your shelf in a browser, collections and curator pages, TXT/MD in place, verified PDF/EPUB download, loopback-only by default with a DNS-rebinding guard, untrusted catalog metadata escaped | Reading progress, bookmarks, in-place PDF/EPUB rendering, or fetching a catalog-only work on click — syncing stays an explicit operator action |
| 70 passing tests and an end-to-end demo | Any central server, account, or delete switch |

**Status:** ~28% toward v1.0, defined as complete software (seed,
adversarial ingest hardening, first discovery and reader slices
done). The core loop — add, catalogue, replicate, survive the
origin, verify — works and is tested. A living network of many
volunteers is the post-1.0 goal; see the [roadmap](ROADMAP.md).

## Run a volunteer node

You are the infrastructure. A node is a shelf: a spare laptop or a
small server is plenty for a personal collection.

```bash
.venv/bin/python scripts/run_node.py --data ./shelf --name my-shelf --port 8788
```

Your node replicates the catalog from peers you sync with and pins the
works your policy accepts. Choose what you preserve: a subject, a
language, a curator's collection, the books your town banned. The
network needs *many* small shelves more than a few big ones.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and
[GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md). Preservationists,
librarians, translators, and protocol people are all welcome — this
project needs judgement about books as much as it needs code.

## License

MIT. See [LICENSE](LICENSE).
