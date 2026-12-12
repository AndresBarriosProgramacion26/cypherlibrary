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
  pseudonym. The key can sign a statement about itself — revocation
  or rotation to a successor (§15) — which is the only succession
  path; there is no pre-committed successor or recovery key yet.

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
Editing a collection after signing invalidates its signature; an
update is a new signed version of the same series.

A versioned collection carries `series` (`cl1ser-<32 hex>`, scoped by
the curator key — the same string under another key is another
list), `version` (1..1,000,000), and `previous` (the collection ID it
replaces; empty only for version 1, which may instead name a legacy
unversioned collection it succeeds). Shelves keep every version they
have seen; the highest version is current, so replaying an old
version never rolls a list back, and a version arriving before its
predecessor is accepted on its signature (history may have gaps).
Two different signed collections at the same highest version are a
fork: neither is current, and the curator resolves it by publishing
a new series. A follower names a list in a pinning policy by its
follow ID, `series@curator-key` (current version, updated on sync),
or by a version ID (that version only); the bare series string
selects nothing, because another key can copy it. Collections
signed before versioning have none of the three fields in their
signed payload and still verify as legacy, unversioned lists.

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
  works, and pins a work only after the assembled bytes
  hash to its work ID — a manifest whose chunks assemble into
  something else is refused and never replaces one already held.
  Fetching is chunk-level and resumable: chunks may come from
  several peers in one round (`sync_from_many`, `sync_from_urls`),
  a corrupt or withheld chunk is routed around when another peer
  serves it, and competing candidate manifests are tried until one
  assembles into the work ID. A work no peer completes stays
  *pending* (`pending.json` plus its verified chunks): never pinned
  or served as held, and the next sync fetches only its missing
  chunks. Pending storage has its own caps (work count and
  `max_pending_bytes`) because a pending manifest is not proven
  until assembly; when assembly proves it false, its chunks are
  discarded. Field, size, and per-sync count caps bound what one
  peer can make a node store; an optional disk budget
  (`max_storage_bytes`) bounds total chunk storage, pending
  included. Anything refused is counted in the sync
  report (`rejected`, `skipped` for budget/caps, `pending` for
  works left incomplete).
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
  an entry, because each announcement verifies on its own. A
  directory travels as one JSON file
  (`cypherlibrary-peer-directory/1`, CLI
  `export-directory`/`import-directory`): export signs the fresh
  announcements the node knows under the curator key and excludes
  the operator's own announcement unless asked, so publishing a
  noticeboard does not link the curator identity to the shelf's
  address; import is hostile-input ingest (4 MiB cap before
  parsing, a publisher signature that does not verify refuses the
  whole file, a future-dated directory is refused, forged/expired/
  duplicate entries are counted and skipped, unknown fields are
  ignored) and dials nothing.
- Announcing is a choice and an announcement is public: it says where
  a shelf lives. A node that never announces is not discoverable
  this way. An announced address must actually be reachable.
  Reachability diagnosis
  (`reachability.py`, CLI `check-address`) classifies an address
  without dialing it — loopback, private LAN, carrier-grade NAT
  shared space (100.64.0.0/10, where home port forwarding cannot
  help), link-local, reserved/multicast, local hostname, public
  literal, DNS name — and, as an explicit operator action dialing
  only the typed address, probes `GET /info` (redirects refused,
  response capped) to say whether a shelf answers there. Probing
  from the same machine or LAN cannot prove the internet path:
  a LAN route may answer where the internet cannot, and routers
  often refuse to hairpin a public address back inside. Multicast
  and unspecified addresses are never public peer addresses.
- **Port mapping** (`portmap.py`, CLI `map-port`/`unmap-port`) is
  the first traversal slice: an explicit operator action asking
  the home router (UPnP IGD) to forward one external TCP port to
  this machine for a bounded lease (60s–24h; 0/permanent refused,
  ports 1024–65535 only), reporting the external address to
  announce. Discovery is SSDP, but a reply is believed only when
  its LOCATION is an http URL on literal private/loopback/
  link-local space *and* that address is the one that answered;
  `--description-url` skips discovery when SSDP is blocked. The
  device description and SOAP replies are size-capped, redirects
  and DTDs are refused, and the SOAP control URL must stay on the
  gateway's host. A conflict (UPnP 718) is reported and the
  existing mapping left untouched. If the gateway's external
  address is itself shared/private space (carrier-grade NAT,
  double NAT), the result carries that warning: one router is
  traversed, not the provider's. Nothing maps a port
  automatically.

## 7. Search

Search runs locally over the node's replicated catalog. Query tokens
must all match; title matches weigh most, then author, then tags, then
other metadata. Matching is case- and accent-insensitive. There is no
search server, so there is no one who can remove a work from
everyone's results — and, honestly, you only find what your node has
seen. Full-text search inside held works is the first slice of the
v0.3 search item (`cypherlibrary/fulltext.py`, CLI
`search --full-text`, reader checkbox): only works whose chunks this
shelf holds are searched, in TXT/MD directly and EPUB/PDF through
the same bounded plain-text extraction as in-place reading; every
query token must appear in some word, matching is accent-insensitive,
and a hit carries a snippet plus chapter/page location when known.
Catalog-only works are never fetched to search them, a work whose
bytes do not parse as their claimed format (or fail verification) is
skipped and counted, and snippets are single printable lines. There
scan is bounded (500 works, 64 MiB per work, 20M characters) and
reports when it stopped early. Extracted segments are cached in a
persistent local index (`fulltext_index.json`, format
`cypherlibrary-fulltext-index/1`: work ID, claimed format, and
location/text segments; at most 2,000 works and 20M characters,
oldest evicted, file capped at 64 MiB on load). The index is derived
data: never signed, synced, gossiped, or bundled, and deleting it
loses only speed. A corrupt file loads as an empty index and
malformed entries are dropped individually. An entry is consulted
only after the held bytes re-verify, only for a work still held, and
only for the format it was extracted as; unpinning a work, or
finding it gone on load, drops its entry, so extracted text never
outlives the copy it came from. Faceted catalog search
(`SearchFilters`, CLI `search --language/--format/--tag/--author/
--year-from/--year-to/--curator/--held-only`, reader filter fields)
narrows the ranked results: within one facet any listed value
matches, across facets every facet must; language/format are exact
(case-insensitive), tag/author accent-insensitive, the curator
filter is the full key or an 8+ hex prefix of it, and `held_only`
is answered by the node from its own chunks, never by the caller.
Filters with no query browse that slice in title order. A record
with no stated year matches no year range. Malformed filters
(backwards range, short/non-hex curator, empty value) are errors
reported to the searcher, not empty results. Facet fields are
curator-asserted metadata; only the curator key is proven by the
signature.

## 8. The local reader

The reader (`cypherlibrary/reader.py`, CLI `read`) is a local web
front end over one node's own catalog and chunks: browse, search,
work/collection/curator pages, TXT/MD opened in place, EPUB opened
in place as plain text extracted in spine order (`epub_text`:
chapter markup is parsed only to recover its words — no scripts,
images, links, or layout — under chapter/byte/text caps, with
hrefs confined to the archive, entity declarations refused per
chapter, and bad chapters skipped with a note), PDF opened in
place as the text its pages show (`pdf_text`: page-tree order,
strings decoded through each font's ToUnicode map when present,
only text-showing operators read — no actions, annotations, links,
images, or layout — under object/page/per-stream/total/text caps,
page dictionaries in compressed object streams included, bad pages
noted while the rest reads, encrypted files refused, and a scanned
PDF extracting honestly to no text), other formats downloaded as
verified bytes for a local reader app. It never fetches
from peers — a catalog-only work says so, and syncing remains the
operator's explicit action. Catalog metadata is untrusted input:
fields are HTML-escaped, downloads are attachments with `nosniff`
and a sandbox policy, and pages carry a no-script
Content-Security-Policy. The reader binds loopback by default and,
when so bound, refuses non-loopback `Host` headers so a public
hostname rebound to 127.0.0.1 cannot read the shelf through the
operator's browser. Binding beyond loopback publishes every held
work to whoever can reach the port; serving peers is `serve`.

Reading progress (want/reading/finished, percent, bookmark note) is
the reader's personal state in `reading.json` beside the node:
local only, never signed, synced, gossiped, or bundled. Saving it
(`POST /progress/<work-id>`) is the reader's one state-changing
route and requires a per-process form token embedded in its pages,
because the Host guard alone cannot stop another website posting a
form to 127.0.0.1. Entries are bounded and validated; a corrupt
file loses bookmarks, never books.

## 9. Catalog bundles (move a catalog by file)

- A **catalog bundle** (`cypherlibrary-catalog-bundle/1`, CLI
  `export-catalog`/`import-catalog`) is one JSON file carrying signed
  records, signed collections, manifests, and fresh peer
  announcements. It is the offline path: bootstrap a shelf, back up a
  catalog, or hand a starter collection to volunteers before any of
  them can reach a peer.
- A bundle carries **no work bytes and no keys**. Export includes
  only entries that still verify, and a manifest only when an
  exported record vouches for its size, chunk count, and Merkle root.
- Import is ingest from an untrusted peer that arrived by file: the
  file is size-capped before parsing (64 MiB), sections are
  count-capped, every record and collection must verify under its
  own signature, a manifest is kept only if a verified record
  vouches for it (and never replaces a manifest already kept), and
  announcements must be fresh. Bad entries are counted and refused
  one by one; unknown fields — anything claiming to be a key, a
  chunk, or a pin — are ignored.
- Imported works are **catalog-only**: their manifests are kept
  *pending*, so a later sync fetches and verifies the chunks (even
  from a peer with chunks but no manifest). Importing pins, fetches,
  and dials nothing; imported announcements are learned, not
  contacted.

## 10. Operator policy (what a shelf pins)

- A node's **pinning policy** is operator data, not protocol: sets
  of languages, tags, formats, curator public keys, and collection
  IDs, plus a per-work size ceiling. An empty set restricts
  nothing; a work must pass every non-empty dimension. It is
  persisted in the node's data directory (`policy.json`, CLI
  `policy set/show/clear`) and binds every sync across restarts.
  The catalog still replicates in full.
- Language, tag, and format are curator-asserted metadata: a
  hostile curator can assert any of them. Curator and collection
  filters check signatures and signed lists, so they cannot be
  faked by relabelling.
- Narrowing a policy deletes nothing. `unpin` is the explicit act:
  it prunes the work's chunks (shared chunks stay), keeps the
  catalog record, and records the work as **declined**
  (`declined.json`) so later syncs do not re-pin it; `allow`
  lifts that. Adding a work by hand always pins and clears any
  decline.
- A corrupt policy or declined file fails closed: the node refuses
  to start rather than silently widening back to pin-everything.
  Unknown policy fields are refused for the same reason.
- The disk budget (`max_storage_bytes`, CLI `--max-storage-mb`)
  bounds stored chunks overall; the pending cap bounds incomplete
  works separately.

## 11. EPUB/PDF metadata prefill (curator-side, not protocol)

`add book.epub --use-epub-metadata` reads the EPUB's Dublin Core
metadata (title, creator, language, date, identifier, subject,
rights) from its package document and prefills the catalog record
the curator signs; explicit options always win, and unstated fields
stay empty — nothing is inferred from the filename or the text.
Rights text is copied verbatim, not interpreted as a licence. The
EPUB is untrusted input: only `META-INF/container.xml` and the
package document it names are read, each capped at 1 MiB, DTDs are
refused (no entity expansion), the package path may not escape the
archive, nothing is extracted to disk, and fields are cleaned and
truncated to catalog limits.

`add book.pdf --use-pdf-metadata` does the same for PDFs: the XMP
packet's Dublin Core fields win, and the Info dictionary the
trailer's `/Info` reference points to (its newest occurrence)
fills gaps — title, author, keywords as tags — so outline/bookmark
`/Title` entries are never mistaken for the work's title. The XMP
packet is capped at 1 MiB with DTDs refused, Info strings are
capped and decoded as UTF-16-with-BOM, UTF-8, or Latin-1, and no
stream is ever decompressed: metadata living only in compressed
object streams yields empty fields, not a guess. Two deliberate
non-mappings: `/CreationDate` is when the file was made, not when
the work was published, so it never becomes the year; `/Creator`
names the producing software, not the author.

Bulk folder import (`add-many <folder>`, curator-side) turns a
folder of EPUB/PDF/TXT/MD files already on disk into signed
records in one reviewed pass: planning is a dry run that signs and
stores nothing and lists each work's title, license, and title
source plus every skip with its reason; `--apply` signs and pins.
EPUB/PDF fields come from each file's metadata and a file stating
no title is skipped rather than guessed from its filename; TXT/MD
titles come from the filename and are labelled as such. Shared
license/language/provenance fill gaps only — a file's own stated
rights win — shared tags are added to each file's own. Symlinks
are never followed, hidden entries and duplicates (already held,
or repeated bytes) are skipped, file count and per-file size are
capped, and a file whose bytes changed since the plan is refused
at apply time.

Fetch lists (`fetch-list <list.json>`, curator-side) cover the
other direction: works already hosted by an existing
public-domain/open-access collection, named by a curator-supplied
JSON list (format `cypherlibrary-fetch-list/1`, at most 100
entries) of URLs with asserted title/author/year/language/license/
provenance/tags and an optional `sha256`/`size` pin of the exact
bytes. Planning dials and signs nothing. `--apply` fetches
HTTPS-only by default (`--allow-http` opts in); loopback, private,
and local-hostname literal addresses are refused unless
`--allow-private`, redirects are followed at most 5 hops with each
target re-checked and no HTTPS-to-HTTP downgrade, and downloads
stream under a 512 MiB per-work and 2 GiB total cap. The bytes
must match the stated format (EPUB metadata parses, PDF header
present, TXT/MD decodes as UTF-8) and any pin; entry fields win,
file metadata fills gaps, and a file stating a different title or
rights than the entry is reported, not silently overridden. A
work whose rights are stated nowhere — entry, shared `--license`,
or file — is skipped rather than signed with unknown rights.
Provenance defaults to the source URL with its query stripped.
Duplicates and already-held works are skipped. A DNS name that
resolves to a private address is not detected; that, and the
truth of the asserted license, rest on trusting the list's
curator, which is what the dry run is for.

## 12. Replication health (local observation, not protocol)

Sync leaves sightings behind. When a peer is seen serving
hash-verified chunks of a work (or, in-process, directly holds every
chunk), the node records a *served* sighting keyed by the address or
name it synced from; when a peer merely offers a manifest in its
catalog, that is a *claimed* sighting. The two keep separate
timestamps in `holdings.json`, because a fresh claim must never
refresh a stale served sighting — listing a manifest proves nothing
about holding its chunks, and a withholding shelf must not keep its
"copy" alive by listing it. Sightings attach only to works known
from a verified catalog record (invented work IDs in a peer catalog
record nothing), are capped (100,000 works, 64 sources per work,
512-character labels, control characters stripped), and expire
after 30 days. `health` reports, fewest first, each known work's
known copies — this shelf plus fresh served sources — as `orphan`
(none anywhere), `at-risk` (below `--min-copies`, default 3), or
`ok`, with claims shown but never counted. This is local observation
only: nothing is signed, gossiped, or bundled, counts are of sources
seen rather than proven independent nodes, a partial source counts
as a source (multi-peer fetching makes it useful) rather than a
full copy, and shelves never met are invisible.

Preservation pledges are the operator's answer to that report: a
local, unsigned commitment to keep one collection's works, stored
in `pledges.json` (fail-closed on load, like the policy — a corrupt
file stops the node rather than silently dropping a commitment).
The target is a follow ID (`cl1ser-...@<curator-key>`, tracking the
series' current version) or an exact version ID (`cl1col-...`); a
bare series ID is refused because it does not name whose list it
is. While a pledge is active, sync pins its works even when the
pinning policy, the accept callback, or an earlier `unpin` would
refuse them, and `unpin` refuses a pledged work until the pledge is
removed or expires — removing a pledge deletes nothing by itself.
An optional expiry stops the binding but keeps the pledge listed;
pledging again renews it, keeping the original date. `pledge list`
and `health` report each pledge as keeping, incomplete (missing
works named), unknown (collection not seen yet), forked (selects
nothing until the curator resolves it), or expired, with the
fewest known copies among its works. A pledge never overrides the
blocklist, key revocation, or the disk budget, and it is not
gossiped or bundled: it binds this shelf and proves nothing to
anyone else.

## 13. Curator blocklist (local trust, not protocol)

Each shelf keeps a local blocklist of curator public keys
(`trust.json`, at most 10,000 keys; a corrupt file stops the node
rather than silently unblocking). A blocked curator's records and
collections are refused at every ingest path — sync (counted
rejected, and never wanted, so they cannot drive fetching or
pinning), catalog-bundle import (their manifests then have nobody
vouching for them), and direct adds — and blocking purges the
records and collections already held plus pending partials no
remaining record vouches for. Works already pinned stay pinned;
`unpin` prunes them. The list itself is never gossiped or bundled.
It may be *shared by file* as a signed blocklist
(`cypherlibrary-blocklist/1`: publisher key, `issued_at`, optional
name ≤120 chars, up to 10,000 unique full 64-hex keys, Ed25519
signature over the canonical payload; `trust export <file>`).
Adoption is never automatic: `trust import <file>` parses the file
as hostile input (2 MiB cap before parsing, strict fields,
future-dated beyond one day refused, signature or the whole file
is refused), previews publisher and how many keys are new, and
blocks nothing until `--apply`; applying purges as blocking does
but always skips the importer's own key and the publisher's. The
signature proves who published the list, never that its entries
deserve blocking — it is one operator's judgement about keys, and
another shelf may judge differently. It blocks a key, not a person — a
spammer can mint a new key — and it is not a delete switch: other
curators' records for the same works, and other shelves' copies,
are untouched. CLI: `trust list|block|unblock <64-hex key>`, `trust export <file>`, `trust import <file> [--apply]`; the
pseudonym cannot be reversed into the key, so `search` and the
reader's curator page show the full key, and blocking the shelf's
own curator key is refused.

## 14. Serving rate limits (local protection, not protocol)

A shelf served over HTTP paces its clients with token buckets
(`ratelimit.py`): per source IP and globally, catalog-shaped
requests (`/catalog`, `/peers`, `/info`, unknown paths; default
burst 20, refill 0.5/second per client, global burst 100 at
5/second) separately from chunk requests (`/chunk/<id>`; burst
300, 30/second per client, global burst 1,500 at 150/second),
plus a cap of 32 simultaneous handler threads. A request both
buckets allow consumes one token from each; a denied request
consumes nothing and is answered `429` with `Retry-After` and a
JSON `retry_after_seconds`; a full thread cap answers `503`. The
sync client honours a `429` by waiting the asked time (capped at
5 seconds) and retrying at most 3 times per request — a peer
demanding a longer or nonsensical wait is not obeyed, and
resumable fetching retries on a later sync. Loopback clients are
exempt by default; `--rate-limit-loopback` removes the exemption
(for a same-machine reverse proxy), `--no-rate-limit` disables
pacing entirely. None of this is signed, gossiped, or visible in
the catalog: it is one volunteer's protection of their own
bandwidth and CPU, and another shelf may pace differently.

## 15. Curator key statements (revocation and rotation)

A curator key may sign a statement about itself (`keystatements.py`):
`{curator, kind, successor, reason, issued_at, signature}`, where
`kind` is `revoke` or `rotate`, `successor` is an optional (for
`rotate`, required) 64-hex public key different from the curator's,
`reason` is free text of at most 500 characters shown to readers and
never interpreted, and the signature is Ed25519 over the canonical
JSON of the other fields. Structural validation (types, bounds, key
formats) runs before signature checking, as for records.

Statements gossip like records: in the `/catalog` response and the
catalog-bundle `key_statements` section, capped per sync/import, and
a shelf applies them **before** the records and collections
travelling with them, so one round carrying both a revocation and
the revoked key's records refuses the records. A shelf stores at
most one statement per curator key, persisted in
`key_statements.json` and loaded fail-closed (a corrupt file stops
the node rather than resurrecting a revoked curator). Stored
statements are capped; past the cap, a statement about a curator
the shelf holds material from is still accepted.

Which statement wins: revocation is terminal against rotation (a
rotation never replaces a revocation, however fresh; a revocation
replaces a rotation, however old); within one kind the newest
`issued_at` wins. Statements future-dated beyond one day of clock
skew are refused at ingest, so a statement cannot win every future
comparison by claiming a far-future date.

Effect. **Revoked:** the shelf refuses every record and collection
the key signed, whenever dated, at sync, bundle import, and direct
adds, and purges the ones already held (dropping pending partials
no remaining record vouches for). Pinned works stay pinned; other
curators' records are untouched. **Rotated:** material dated up to
`issued_at` stays welcome; later-dated material is refused and
purged — new material must come from the successor. Signing new
records with a key the shelf knows is revoked or rotated away is
refused locally. CLI: `key status [key]`, `key list`, `key revoke
[--successor HEX] [--reason TEXT]`, `key rotate HEX [--reason
TEXT]`; the reader's curator page shows the statement and successor.

Honest limits: a statement proves the signer held the key, not that
the signer is the original owner — a thief can revoke the key or
rotate it to an attacker's successor, and the first statement to
reach a shelf wins. Record `created_at` is signer-asserted, so
after a rotation a thief holding the old key can backdate junk to
before `issued_at`; rotation is planned succession, revocation is
the compromise tool. A shelf that never syncs with one that learned
a statement never learns it.

## 16. Proxy sync (transport option, not protocol)

Outgoing sync may route every connection through a SOCKS5 proxy
(`sync --proxy socks5://host:port`, `sync-known --proxy ...`):
catalog, chunks, peer gossip and redirects all travel through the
proxy. Hostnames are sent to the proxy as names (SOCKS5 address
type 3) and resolved there — never locally — so `.onion` shelf
addresses work and peer names do not appear in local DNS lookups;
literal IPs travel as IPs. Only the no-authentication method is
offered; a proxy demanding username/password, credentials embedded
in the proxy address, a missing port, or a non-SOCKS5 scheme is
refused before anything dials. Environment proxy variables are
ignored for proxied sync. Failure is closed: a dead or refusing
proxy raises, and no request falls back to a direct connection.
HTTPS peers keep certificate verification against the peer's name
inside the tunnel. The private-address skip in `sync-known` still
applies through a proxy. What anonymity this gives is the proxy
network's property, not this protocol's: plain HTTP through a
proxy is readable at its exit unless the peer address is `.onion`
or HTTPS.

## 17. What the protocol does not do yet

No hole punching, relays, or NAT-PMP/PCP (UPnP port mapping
traverses one home router; carrier-grade NAT still wins), no
encrypted peer links by default, no
encryption of works, no storage proofs or replication incentives, no
in-place PDF/EPUB layout or images (in-place reading is plain
text), no installable
reader app yet. See
[ROADMAP.md](../ROADMAP.md) and [THREAT_MODEL.md](THREAT_MODEL.md).
