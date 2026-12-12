# CypherLibrary Protocol Spec (v0.1)

This document describes what the v0.1 code actually does. Where the
design intends more than the code implements, it says so.

## 1. Works and chunks

- A **work** is a file: a book, paper, or document in any format
  (PDF, EPUB, TXT, MD first). v0.1 treats files as opaque bytes.
- **Work ID**: `cl1-<sha256(file bytes), hex>`. Content-addressed:
  identical files share an ID everywhere, which gives deduplication
  for free and lets any reader verify any copy.
- A work is split into **chunks** of 256 KiB by default (configurable).
  A chunk's ID is the SHA-256 of its bytes. Identical chunks inside a
  work are stored once.
- A **manifest** records the work ID, total size, chunk size, the
  ordered chunk IDs, and a **Merkle root** over the chunk IDs
  (pairwise SHA-256; an odd node at a level is promoted unchanged;
  the empty work's root is the SHA-256 of the empty string).
- **Assembly** verifies every chunk hash, the total size, and the
  work ID. Any mismatch raises an integrity error; a tampered or
  incomplete copy is refused, never silently served.

## 2. Identities

- Reading and searching need no identity.
- Publishing a catalog record or collection uses a locally generated
  **Ed25519 keypair**. The public key is the curator's identity; the
  pseudonym is `curator-<first 12 hex of sha256(public key)>`.
- There are no accounts and no recovery. Lose the key, lose the
  pseudonym.

## 3. Catalog records

A catalog record is a signed JSON object describing one work:

| Field | Meaning |
| ----- | ------- |
| `work_id` | content ID of the work described |
| `title`, `author`, `year`, `language`, `edition` | bibliographic metadata (`author` describes the work; it is not an account) |
| `isbn`, `doi` | standard identifiers when present |
| `license` | rights statement as claimed by the curator (e.g. public domain, a named open license, all rights reserved) |
| `provenance` | where this copy came from, as claimed by the curator |
| `tags` | free-form subject tags |
| `format`, `size`, `merkle_root`, `chunk_count` | file facts, checked against the manifest on sync |
| `edition_of` | work ID of another edition of the same work (edition linking) |
| `curator`, `created_at`, `signature` | signer public key, timestamp, Ed25519 signature over the canonical JSON of all other fields |

- **Record ID**: `cl1rec-<sha256(canonical unsigned record)>`.
- Anyone may publish a record for any work. Multiple records per work
  are normal (different curators, corrected metadata). Readers decide
  whose records to trust; the protocol only guarantees a record was
  signed by the key it claims and has not been altered since.
- Metadata claims (license, provenance, authorship) are claims, not
  proofs. The hash proves the *bytes*; judgement about the *record*
  belongs to curators and readers.

## 4. Collections

A collection is a signed, ordered list of work IDs with a name and
description: a reading list, a syllabus, a preservation pledge.
**Collection ID**: `cl1col-<sha256(canonical unsigned collection)>`.
Readers choose which collections to follow; no collection is canonical.
Editing a collection after signing invalidates its signature; publish
a new one instead.

## 5. Nodes, pinning, and sync

- A **node** is a volunteer's shelf. It stores catalog records,
  collections, manifests, and chunks, in memory or on disk
  (`records.json`, `collections.json`, `manifests.json`, `pinned.json`,
  `chunks/<chunk-id>`).
- **Pinning policy**: catalog records and collections are always
  replicated (they are small). Chunks are fetched and kept only for
  works the node's policy accepts (`accept_work` predicate; default:
  accept all). This is the sovereignty rule: no central delete switch,
  and no forced hosting either.
- **Sync is pull-based gossip.** A node asks a peer for its catalog,
  structurally validates and signature-checks every record and
  collection, checks each manifest against a signed record's size,
  Merkle root, and chunk count, fetches missing chunks for accepted
  works into staging, and pins a work only after the assembled bytes
  hash to its work ID — a manifest whose chunks assemble into
  something else is refused and never replaces one already held.
  Field, size, and per-sync count caps bound what one peer can make
  a node store; an optional disk budget (`max_storage_bytes`) bounds
  total chunk storage. Anything refused is counted in the sync
  report (`rejected`, or `skipped` for budget).
- Sync runs in-process between node objects and over HTTP between
  machines:
  - `GET /info` — node name, protocol version, statistics.
  - `GET /catalog` — records, collections, manifests as JSON.
  - `GET /chunk/<chunk-id>` — one chunk, base64-encoded.
  - `GET /peers` — peer announcements this node knows, as JSON.

## 6. Peer discovery (no central registry)

- A **peer announcement** (`cl1peer-…`) is a node stating, under its
  own node key (separate from any curator key, so announcing an
  address does not link it to published records), the http(s) base
  URLs where it is reachable, with `created_at`/`expires_at`.
  Lifetime is capped at 30 days; expired or future-dated
  announcements are refused, and a newer announcement from the same
  key replaces an older one while an older one never replaces a
  newer one, so replay cannot roll a peer back to a stale address.
  Addresses carry no embedded credentials or fragments.
- Announcements **gossip**: syncing with a peer also learns the
  announcements it knows (`/peers`, capped per sync and in total),
  each still verified under its own key. Learning an announcement
  never dials it. `sync_from_known_peers` is the explicit operator
  action, and by default it refuses loopback/private/reserved
  literal addresses and local hostnames, so a hostile announcement
  cannot turn a node into a probe of its own local network; LAN
  volunteers opt in with `allow_private`.
- A **peer directory** (`cl1dir-…`) is anyone's signed list of
  announcements. Readers choose which directories to read, as they
  choose curators; a publisher can omit or include but cannot forge
  an entry, because each announcement verifies on its own.
- Announcing is a choice and an announcement is public: it says where
  a shelf lives. A node that never announces is not discoverable
  this way. There is still no NAT traversal: an announced address
  must actually be reachable.

## 7. Search

Search runs locally over the node's replicated catalog. Query tokens
must all match; title matches weigh most, then author, then tags, then
other metadata. Matching is case- and accent-insensitive. There is no
search server, so there is no one who can remove a work from
everyone's results — and, honestly, you only find what your node has
seen. Full-text search inside works is a roadmap item.

## 8. The local reader

The reader (`cypherlibrary/reader.py`, CLI `read`) is a local web
front end over one node's own catalog and chunks: browse, search,
work/collection/curator pages, TXT/MD opened in place, other formats
downloaded as verified bytes for a local reader app. It never fetches
from peers — a catalog-only work says so, and syncing remains the
operator's explicit action. Catalog metadata is untrusted input:
fields are HTML-escaped, downloads are attachments with `nosniff`
and a sandbox policy, and pages carry a no-script
Content-Security-Policy. The reader binds loopback by default and,
when so bound, refuses non-loopback `Host` headers so a public
hostname rebound to 127.0.0.1 cannot read the shelf through the
operator's browser. Binding beyond loopback publishes every held
work to whoever can reach the port; serving peers is `serve`.

## 9. What the protocol does not do yet

No NAT traversal, no anonymity transport, no
encryption of works, no storage proofs or replication incentives, no
parsing of document internals, no installable reader app yet. See
[ROADMAP.md](../ROADMAP.md) and [THREAT_MODEL.md](THREAT_MODEL.md).
