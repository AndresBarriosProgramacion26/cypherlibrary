# CypherLibrary Protocol Spec

This document describes what the code actually does. Where the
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
- Signing and verification use the native Ed25519 library when it is
  installed (fast, constant-time — the preferred path). The
  single-file `cypherlibrary.pyz` cannot load native code from inside
  a zip archive, so on a bare Python 3.10+ interpreter a
  standard-library-only fallback (`cypherlibrary/_ed25519.py`) does
  the same mathematics: identical keys and signatures, strict
  verification (canonical encodings, `S` below the group order,
  small-order keys/`R` refused), but slower and not constant-time.
  The seed is the same 32 bytes either way, so an identity crosses
  between the two paths unchanged.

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
- Text fields carry no terminal or direction controls: escape
  sequences, other C0/C1 controls, and bidirectional
  override/isolate characters in any field make the record
  structurally invalid, however valid its signature — catalog text
  is printed in terminals and shown in the reader on every shelf
  that syncs it. Single-line fields also refuse newlines; license
  and provenance may carry newlines and tabs. Ordinary Unicode
  spaces and the zero-width joiner/non-joiner (needed by Indic and
  Persian/Arabic script and emoji sequences) stay allowed, and a
  title or tag with no visible character at all is refused. A
  shelf likewise refuses to sign such a record itself, before
  storing or pinning anything.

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
signed payload and still verify as legacy, unversioned lists. The
name and description obey the same text rule as catalog records
(no terminal/direction controls; the description may be
multiline), and a name with no visible character is refused.

## 4A. Signed notes (comments and reviews)

A note is a signed comment or review bound to one work by its
content hash (`work_id`), signed with the same curator key that
signs catalog records and collections. **Note ID**:
`cl1note-<sha256(canonical unsigned note)>`; a random nonce in the
signed payload makes two identical notes by one key distinct
records. A review may carry a rating of 1-5; a comment may not.
Text is bounded (5,000 characters, multiline, the same
no-terminal/direction-controls rule as catalog fields) and the
claimed `created_at` is the signer's word, not proof — shelves
order by it, no rule depends on it.

Notes replicate like catalog records: in sync (`notes` in the
`/catalog` payload), in catalog bundles, under the same fresh-key
and per-curator intake budgets, plus storage caps of 1,000 notes
per work and 50 per curator per work. A shelf accepts a note only
about a work it knows (a catalog record or a manifest); notes
about unknown works are refused rather than stored as unbounded
spam surface, and a later sync re-offers them once the work is
known. Blocked curators' notes are refused and purged; a key
revocation purges the key's notes and a rotation purges its
later-dated ones, exactly as for records. There is no central
moderation and no account: identity is the key, each reader
follows and blocks curators for themselves, and spam is bounded
by the caps and budgets, not solved.

**Following a curator** is a purely local reader choice
(`follows.json` on the shelf, capped at 256 keys, fail-closed on
load): it is never signed, gossiped, or bundled, because who you
follow is your business. On a work page, notes from followed
curators come first, marked as such, chronological by claimed
date within each group; the reader's Following page lists their
recent notes and current collections across works, same order.
There is no ranking algorithm and no engagement metric. A followed
curator counts as known for the fresh-key intake budget, so their
material replicates preferentially within the same per-curator and
byte budgets as everyone else — following is preference, not an
unbounded auto-download. Blocked beats followed: blocking ends
the follow and purges as above, and a blocked key cannot be
followed until unblocked. Discovery of curators still comes from
works, notes, and collections you encounter; there is no directory.


**Writing your own text** (reader `/write`, linked from every
page's navigation) publishes a work into the library: title,
author (prefilled with the shelf pseudonym, editable), language,
license/rights (a short list or the writer's own words), tags,
and plain text/Markdown up to 1,000,000 characters, stored as
`.md` through the identical `node.add_work` path an uploaded
book takes — same content-addressed work, signed record,
searchable, readable, replicable. This is publishing a work,
not a newsletter or feed: no subscriptions, no timeline (that
is the sibling publishing project's ground). There are no
in-place edits: changing the text publishes a new work linked
to the old by `edition_of`, and the work page's *Publish a new
edition* link prefills the form from the earlier record. A
refused draft (empty title/text, oversized, an edition link
naming no known work) redisplays with the writing intact; the
same per-process form token as add/note guards the POST, and
textarea CRLF lines are normalized to LF so the same writing
hashes the same from any browser. Rich formats enter through
Add a book; identity is the shelf key. Writing from a terminal
needs no new command: `add` on a `.md` file is the same act.

## 5. Nodes, pinning, and sync

- A **node** is a volunteer's shelf. It stores catalog records,
  collections, manifests, and chunks, in memory or on disk
  (`records.json`, `collections.json`, `manifests.json`, `pinned.json`,
  `chunks/<chunk-id>`). Shelf state files are hostile input on load
  (a shelf travels in backups and copied folders): each is read
  under a shared 256 MiB cap — the same cap `doctor` and `repair`
  apply — deeply nested JSON is refused rather than crashing the
  shelf, and the fail-closed files turn that refusal into a startup
  error naming the file. Presence is judged without following
  links and a symlink at a state file's name is refused unfollowed,
  so a dangling link at `trust.json` (or a link to an empty list
  stored elsewhere) cannot fail the fail-closed files open; the
  `chunks/` directory must likewise be a plain directory inside
  the shelf — the node refuses to start, and to save, while it is a
  symlink or not a directory, because loading through it would
  serve outside chunks as this shelf's and the save-time prune
  would delete 64-hex files in the target directory. Saving replaces each state file atomically
  through an exclusively created temporary file renamed over it, so
  a crash mid-save leaves the previous file whole and a symlink
  planted at a state file's name is replaced itself, never followed
  onto its target. A state file whose payload the process
  already wrote -- or loading proved already on disk -- and
  whose on-disk stamp (inode, size, mtime, ctime) is exactly
  the stamp that write or load left, is not rewritten
  -- the catalog/collections/manifest dicts carry a mutation
  version so an unchanged one is not even re-serialized, the
  smaller sections compare serialized text (on the first save
  after loading, the digest of the bytes loading read), and
  the chunk directory is listed by name and type with the
  per-file repair scan running only when the listing disagrees
  with the chunk set. Loading seeds that memory only for
  files it read cleanly and completely: a versioned dict only
  when every entry was kept exactly once, in order,
  round-tripping exactly, so a section loading cleaned --
  dropped, deduplicated, capped, filtered, or repaired
  entries -- is still written by the first save, as is any
  smaller section whose serialization no longer hashes to
  the bytes read. Anything deleted, edited, or swapped for a
  symlink since the write or load has a different stamp or
  listing and is repaired exactly as an always-rewriting save
  repaired it. A chunk file must be a regular file no larger
  than the protocol's maximum chunk size, refused unread otherwise,
  and a symlink planted at a chunk's name is likewise replaced,
  never written through. The same rule covers file paths the
  operator hands the CLI: an output write (`get --out`,
  `export-catalog`, `trust export`, `export-directory`) opens
  with `O_NOFOLLOW`/`O_NONBLOCK` and checks the descriptor is a
  regular file before truncating, so a symlink planted at the
  output name is refused rather than followed onto its target
  and a FIFO there refuses instead of hanging — overwriting a
  plain regular file stays allowed. A named input (bundle,
  directory, fetch list, blocklist, commons package, the file
  `add` catalogues) opens non-blocking and must be a regular
  file before anything is read, so a FIFO or device at that path
  is a named refusal, never a hang or an endless read; a symlink
  to a regular file is followed on input, because the operator
  named that file.
- **JSON nesting cap.** Every JSON ingest path — peer catalog,
  chunk, peer and holder answers, catalog bundles, commons
  packages, peer directories, fetch lists, signed blocklists,
  backup manifests, relay request bodies and answers, the
  reachability probe, PCP mapping state, `relay.json`, and the
  shelf state files above — parses through one shared helper that
  refuses containers nested past 100 levels. Legitimate shapes
  nest a handful of levels; the cap sits far below the parser's
  stack, so over-nested JSON (including a deeply nested value
  hidden inside an otherwise valid entry) becomes each surface's
  normal refusal — its named error, a not-a-shelf probe result, a
  counted failed peer, a relay 400 — never a `RecursionError`
  traceback in parsing or in later recursive handling.
  `relay.json` is also size-capped (64 KiB) before parsing and
  refused unread past it, never overwritten.
- **Key files.** `curator.key`/`node.key` are hostile input too:
  reading refuses a symlink (never followed to a key stored
  elsewhere), a non-regular file, and anything past 4 KiB, and a
  group/world-readable key is tightened to 0600 as it loads
  (`doctor` reports the loose mode instead of fixing it). A new
  key is written to an exclusively created 0600 temporary file
  and published by hard link, which fails rather than replacing
  anything already at the name — racing first runs mint one key
  between them, a planted link receives nothing, and the secret
  is never briefly readable at the umask's mode. A damaged key
  refuses the command by name; it is never silently replaced.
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
  assembles into the work ID. Chunk requests pipeline up to eight
  at a time per work (`MAX_PARALLEL_CHUNK_FETCHES`, windowed so a
  huge manifest queues neither unbounded work nor unbounded
  unverified bytes). First choice among sources is spread by rank
  weight (sources arrive in reputation order; weights n, n-1, ...,
  smoothed so choices interleave, at most eight sources take first
  choices, the rotation continues across works in one sync), so
  parallel fetching does not hammer the best-known shelf alone;
  fallbacks after the first choice stay in reputation order.
  Worker threads touch no node state — results are
  folded in on the sync thread, and reputation recording is
  lock-serialized. A peer that answers 429 switches to serialized
  chunk requests for the rest of that sync, and 429 retries are
  bounded by cumulative wait (15 seconds) rather than count alone,
  so parallel workers cannot contend with each other past a tight
  chunk budget while a hostile peer still cannot stall a sync.
  Works are fetched rarest-first: pledged works first, then fewest
  sources this shelf has itself seen serving verified chunks
  (sightings are a scheduling hint only; an unknown work counts as
  one claimed copy, verified-rare before unknown, pending partial
  before fresh start, work ID breaks ties), so the offering peer's
  catalog order cannot starve a rare work of disk budget. Chunks
  within a work are fetched rarest-first too, from per-chunk
  availability: `/catalog` carries an `availability` bitmap per
  manifest (`1`/`0` per chunk, in manifest order, total capped —
  past the cap a work is omitted and its status is unknown, never
  guessed), and in-process holding is directly observable. The
  chunk fewest sources claim is asked first (nobody-claims-but-
  somebody-might just after proven single-holder; stated-lacking
  everywhere last), first choice spreads by rank weight among the
  sources claiming the chunk, then unknown-status sources, then
  sources stating they lack it. Availability is a scheduling hint
  only: a peer may lie either way, so every source stays a
  fallback, malformed bitmaps are ignored entry by entry (an
  older peer stating nothing leaves every status unknown, never
  absence), and verification is unchanged. First choice is
  speed-aware within the sync: stride scheduling by rank weight
  scaled by each source's measured time to serve verified chunks
  (exponentially weighted seconds per byte, sub-5ms serves floored
  as noise, a slower source's weight cut at most fourfold, an
  unmeasured source explored at full weight, requests in flight
  counting against the effective pass, a forced solo choice
  advancing no pass). Only verified chunks earn speed credit, and
  measurements are not persisted — speed is a property of the
  moment and the path, not a reputation. A work no peer completes stays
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
  - `GET /catalog` — records, collections, manifests, key
    statements, and per-manifest chunk-availability bitmaps as JSON.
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
  volunteers opt in with `allow_private`. The judgement is by the
  address named, in every spelling the resolver accepts (`127.1`,
  the single integer `2130706433`, hex, octal, percent-encoded
  hostnames, trailing-dot `localhost.`), and a numeric-looking host
  that names no valid address fails closed. Peer addresses and
  fetch-list URLs state internationalised names in punycode; a raw
  Unicode hostname is refused.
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
  ignored) and dials nothing. Cheap refusals precede signature
  verification, here and on the other signed-object intake paths:
  an entry that cannot be learned regardless of its signature —
  expired or future-dated, older than the newest entry for its
  key, not newer than the announcement already held, or a new key
  while the known-peer cap is full — is counted under that reason
  without being verified (so a forged entry in such a position
  counts expired/duplicate/already-known, not rejected), and per
  key only the newest learnable entry is verified first, falling
  through to older entries only if it fails. The same ordering
  guards bundle peer/holder sections (a not-newer-than-held entry
  counts rejected unverified), announcement, holder-statement,
  and key-statement intake at their storage caps (a key statement
  about a known curator is never refused by the cap), and sync
  ingest of records/collections signed with a revoked or
  rotated-away key. Anything that can still be accepted verifies
  exactly as before.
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
  automatically. NAT-PMP (`map-port --protocol nat-pmp`,
  RFC 6886) asks the default gateway (or `--gateway`, a literal
  private/loopback/link-local/shared-space address only) over
  UDP 5351 under the same lease/port bounds, for routers that
  offer it instead of UPnP: the external address is asked for
  first (a silent gateway opens nothing), replies are believed
  only from the gateway's address and port 5351 with the exact
  length/version/opcode and the internal port echoed, requests
  retransmit on the RFC's doubling schedule within the caller's
  timeout, a granted external port or lease different from the
  request is reported as granted, and a lease longer than
  requested or a privileged granted port is deleted again and
  refused. `unmap-port --protocol nat-pmp` deletes by internal
  port and requires the gateway to confirm a zero lease. PCP
  (`map-port --protocol pcp`, RFC 6887 MAP opcode, UDP 5351)
  asks the same gateway (same address rules and default-gateway
  discovery) under the same bounds: version 2, requested
  lifetime the bounded lease, client address IPv4-mapped,
  protocol 6 (TCP), suggested external port the requested one,
  suggested external address all zeros (no preference), no
  options. The 12-byte random mapping nonce is the mapping's
  identity: it is persisted owner-only in `pcp-mapping.json`
  beside the node state (write-then-replace; a corrupt file
  fails closed before anything is sent), re-running renews the
  same mapping, the CLI prints the nonce, and `--nonce`
  supplies it when the record is lost. A reply is believed only
  from the gateway's address and port 5351, at most 1100 bytes,
  version 2 with the response bit and MAP opcode, echoing the
  nonce, protocol, and internal port, with any options parsing
  within bounds (unknown options skipped); a nonzero result
  code is a definitive refusal reported by RFC name
  (NOT_AUTHORIZED, MALFORMED_REQUEST, UNSUPP_VERSION, and the
  rest), requests retransmit on the RFC 6887 schedule (3s
  initial, doubling with +/-10% randomization, capped) within
  the caller's timeout, and the assigned external address/port
  and granted lifetime are reported as granted — an overlong
  lifetime or privileged assigned port is deleted again (same
  nonce, lifetime 0) and refused, and a shared/private assigned
  address carries the carrier-grade/double-NAT warning. The
  response epoch time is recorded; an epoch that goes backwards
  is reported as a gateway reboot that already cleared earlier
  mappings. `unmap-port --protocol pcp` sends lifetime 0 with
  the recorded or `--nonce` nonce and succeeds only when the
  gateway confirms a zero lifetime naming an assigned port; a
  nonce disagreeing with the record, no nonce at all, a result
  code refusal, or a reply naming no mapping are all reported
  failures, never a claimed removal.
- **Reflexive address discovery** (`stun.py`, CLI
  `reflexive-address <host:port>`) is the diagnostic slice before
  any hole punching: an explicit operator action asking a STUN
  server the operator names (RFC 5389 Binding request, header
  only, random 96-bit transaction ID) what source address it
  observed — the NAT mapping the UDP request created or reused.
  There is no built-in or default server, because asking tells
  that server this machine's address; nothing asks on serve,
  announce, or sync. The spec is a plain host:port (bracketed
  IPv6); a scheme, credentials, a path, a zone identifier, or a
  missing/out-of-range port is refused before anything dials,
  and a resolution failure is named. At most a few resolved
  addresses are tried, retransmits double (0.5s, 1s, 2s, ...)
  within the caller's timeout, and the socket is connected so
  the kernel delivers only the asked server's datagrams. A reply
  is believed only from that resolved address and port, with the
  magic cookie and transaction ID echoing the request, the
  declared length matching the datagram exactly (no truncation,
  no trailing junk), every attribute parsing within bounds, and
  the datagram under a 2 KiB cap; XOR-MAPPED-ADDRESS (IPv4 and
  IPv6) wins, MAPPED-ADDRESS is the fallback only when XOR is
  absent, duplicates and unusable claimed addresses (port 0,
  unspecified, multicast) are refused. Invalid replies are
  ignored and counted — a forged or stale datagram must not kill
  a query the real server is about to answer — while an error
  response naming the transaction is definitive and reported
  with its sanitized error code and reason. The reflexive
  address is classified with the same assessment as
  `check-address`, so a carrier-grade-NAT shared address carries
  that warning. A loopback/LAN server is allowed — the operator
  typed it, the `check-address` posture, unlike learned
  announcements in `sync-known` — with a warning that it only
  ever sees the LAN side. The result is diagnosis, not
  traversal: the mapping may be endpoint-dependent (symmetric
  NAT), nothing keeps it alive or punches through it, and a UDP
  mapping from an ephemeral port gives the TCP shelf no
  reachable address to announce.
- **UDP hole-punch probe** (`holepunch.py`, CLI
  `punch-probe <host:port> [--local-port N] [--seconds S]
  [--interval S] [--token T]`) tests whether a UDP path opens
  between two NATted machines: both operators run it toward each
  other's reflexive address at roughly the same time, sending
  fixed-shape 28-byte probes (magic, truncated token hash,
  sequence) from a fixed local UDP port — `--local-port` 0 lets
  the OS pick, otherwise unprivileged only, ideally the port
  `reflexive-address` reported so the NAT mapping can coincide
  with the peer's target — for a window capped at 120 seconds at
  a capped rate (interval 0.1–10 seconds). Explicit operator
  action only, no default peer, nothing probes on serve,
  announce, or sync. The hostname is resolved once and only the
  first usable address is probed and named; multicast,
  unspecified, and broadcast peers are refused; a private/
  loopback peer is allowed with a LAN-only warning and a
  carrier-grade-NAT peer with an expect-timeout warning. A
  datagram counts only from the exact resolved peer IP and port
  with the exact probe shape and, when a token was agreed
  (8–64 letters/digits/`-`/`_`, validated without echoing it),
  a matching token hash compared in constant time; the token
  itself never travels or is logged. Wrong-source, wrong-shape,
  and token-mismatch datagrams are ignored and counted under a
  receive-size and total-datagram cap, and the first unexpected
  source of a probe-shaped datagram is named (the
  endpoint-dependent/symmetric-NAT tell). Received probes are
  never answered, so the probe cannot reflect or amplify;
  sending continues for two intervals after the first valid
  probe (within the window) so the peer's filter can open too.
  Send failures are counted, not fatal; a timeout is a result,
  not an error. The token filters strays, it does not
  authenticate (an observed probe hash can be replayed inside
  the window), and without one any probe-shaped datagram from
  the peer address counts. Success proves a UDP path existed
  during the window only: it does not make the TCP shelf
  reachable, keeps no mapping alive past the window, and fails
  under endpoint-dependent or carrier-grade NAT.
- **Integrated hole-punch transport** (`punchtransport.py`, CLI
  `punch-serve <host:port> [--local-port N] [--seconds S]
  [--token T]` and `punch-sync` with the same options) carries
  shelf traffic over the punched UDP path. The serving side
  punches probes toward the one named peer while answering its
  GETs for a bounded window (at most 3600 seconds); the syncing
  side punches toward the peer and syncs through a loopback-only
  HTTP bridge that lives only for the sync, so `sync_from_url`
  verification, ingest caps, and resumable fetching are
  identical to HTTP sync (holdings/reputation name the peer as
  `punch-udp://<host:port>`, never the ephemeral bridge). Only
  the relay's five read-only paths are served (`/info`,
  `/catalog`, `/peers`, `/holders`, `/chunk/<64 hex>`), answered
  by the same `Node.handle_get`. One GET per request/response:
  the JSON body (capped at 64 MiB) is fragmented into
  ~1200-byte datagrams with sequence/total/body-length, a
  64-fragment window, client ACKs carrying a bitmap, and
  retransmission of missing fragments on ACK gaps and on a
  timer, bounded by retransmit rounds, inactivity, and the
  operator's window; malformed datagrams are ignored and
  counted. Anti-amplification: a request without a valid
  challenge cookie receives only a small challenge (never larger
  than the request) carrying a stateless cookie — HMAC under a
  per-process secret over source address/port, a 30-second time
  bucket, request id, and path — and fragments flow only after
  the client echoes it, proving return-routability; challenges
  are paced per source. Only the exact resolved peer
  address/port is served. An agreed token rides as an HMAC
  proof bound to request id and path; a wrong/absent proof gets
  silence. New validated requests pass the HTTP serving rate
  limits (429 body after the cookie proof). Limits: no
  standing reachability (a rendezvous/signaling server below
  exchanges the addresses, but both operators still run at
  roughly the same time inside the window), no keepalive past
  the window (inside it, the serving side probes every second
  and the syncing side probes after 15 idle seconds, so local
  ingest between GETs does not let its mapping lapse),
  endpoint-dependent/carrier-grade NAT may fail
  (relay is the fallback), one answer at a time with sequential
  fetching, and the path is neither anonymity nor encryption —
  catalog and chunks are readable on it, integrity rests on
  signatures and hashes as over plain HTTP.
- **Punch invites** (`punchinvite.py`, CLI `punch-invite
  <host:port> <file> [--minutes N] [--note TEXT] [--force]
  [--reply-to <received-file> [--expect-inviter KEY]]`,
  inspected by `punch-invite-check <file>
  [--expect-inviter KEY]`, consumed by `punch-sync --invite
  <file>`, `punch-serve <host:port> --invite <file>`,
  `punch-serve --reader-invite <file>
  [--expect-inviter KEY]`, and `punch-sync --own-invite
  <file> <host:port>`) package one side's half
  of the rendezvous so nobody hand-copies an address and token:
  format `cypherlibrary-punch-invite/1`, one JSON object with
  exactly the fields `format`, `inviter` (curator public key),
  `role` (`serve`), `address` (the inviter's reflexive
  host:port), `issued_at`, `expires_at`, `token` (freshly
  generated — or, in a counterpart, reused from the invite it
  answers — 32 token-alphabet characters), `note` (at most 200
  characters, no controls), and `signature` over the canonical
  unsigned payload. Lifetime is at most 24 hours; an expired
  invite, one future-dated beyond 300 seconds of clock skew, an
  oversized file (16 KiB cap before parsing), unknown/missing
  fields, wrong types, a multicast/unspecified/broadcast literal
  address, or a signature that does not verify is refused whole,
  before anything dials — reading an invite never dials, resolves,
  or prints the token. The sync side takes peer address and token
  from the file (a peer argument or `--token` alongside
  `--invite` is a reported conflict, never an override); the
  serving side either names the reader's reflexive address and
  takes only the token from its own invite, or — when the
  reader issued the invite naming the *reader's* reflexive
  address — runs `punch-serve --reader-invite <file>` and
  takes both the peer address and the token from that file,
  naming no peer at all. A peer argument, `--token`, or
  `--invite` beside `--reader-invite` is a usage error
  (exit 2) refused before the file is read, never an
  override. The reader presents the token from that same
  reader-issued file with `punch-sync --own-invite <file>
  <host:port>`: token only, the serving peer still named by
  hand, because the reader's invite names the reader's
  address, not the server's. `--invite`, `--token`, or
  `--expect-inviter` beside `--own-invite` (the invite is
  the reader's own, so there is no inviter to expect) and a
  missing server address are usage errors (exit 2) refused
  before the file is read; a hostile or expired own invite
  is refused before any datagram, like every invite. Whoever
  received an invite answers it with `punch-invite
  <own-host:port> <file> --reply-to <received-file>
  [--expect-inviter KEY] [--minutes N] [--note TEXT]
  [--force]`: the received invite is verified first with the
  same hostile-input refusal (expired, tampered, oversized, or
  missing writes nothing, and the token is never printed),
  and the counterpart is signed by this side's curator key,
  names this side's reflexive address, and reuses the
  received token — so `punch-serve --reader-invite
  <counterpart>` meets `punch-sync --invite <original>`, or
  the mirror, with no address hand-typed on either side. The
  counterpart never outlives the invite it answers: with no
  `--minutes` it expires exactly when that invite does
  (subject to the 24-hour lifetime cap under clock skew),
  and `--minutes` reaching past the remaining window is
  refused outright, never silently capped to a window the
  operator did not ask for. `--expect-inviter` here
  authenticates whose invite is being answered, with the
  same full-key-or-8+-hex-prefix semantics: malformed, or
  the flag without `--reply-to` (an invite issued from
  scratch has no inviter to expect), is a usage error
  (exit 2) before anything is read or written, and a
  mismatch is refused before writing, naming expected
  versus the full actual key. The counterpart file must not
  be the received file itself, so answering cannot destroy
  the only copy of the original. The received note is not
  copied — words are never re-signed under a key that did
  not write them. Holding the received file already meant
  holding its bearer token, so minting a counterpart grants
  no new power; but the counterpart is another bearer copy
  of that token until expiry, delivered out of band like
  the original. `punch-invite-check` is the reader's pre-flight:
  the same hostile-input refusal, then the inviter pseudonym and
  full key, serving address, issue/expiry (UTC) and time
  remaining, and the note (through the terminal printable
  filter) are printed with the warnings that the signature
  proves only that that key signed it — anyone can sign an
  invite with their own key — and that the file is a bearer
  credential until it expires; checking dials and resolves
  nothing and opens or creates no shelf, so it works before the
  reader has a node. `--expect-inviter` takes the full 64-hex
  key or its first 8+ hex characters (the `search --curator`
  convention, case-insensitive); a malformed expectation is a
  usage error before the file is read, and a mismatch is
  refused naming expected versus the full actual key, never
  reported as ok. The same `--expect-inviter KEY` on
  `punch-sync --invite <file>` enforces the expectation at
  dial time with identical semantics — malformed expectation
  (or the flag without `--invite`, where there is no inviter
  to expect) is a usage error before the file is read, and a
  mismatch is refused after the signature verifies but before
  any datagram, naming expected versus the full actual key —
  so the pre-flight check is no longer a forgettable step
  between a bearer invite and the first datagram.
  The same `--expect-inviter KEY` rides
  `punch-serve --reader-invite <file>` with identical
  semantics — malformed expectation, or the flag without
  `--reader-invite` (beside a hand-typed peer or this shelf's
  own `--invite`, where there is no reader inviter), is a
  usage error before the file is read, and a mismatch is
  refused after the signature verifies but before any socket
  or datagram, naming expected versus the full actual key —
  so the serving shelf does not punch toward whoever signed a
  bearer invite; the expected reader key must be learned out
  of band, as the file itself is delivered out of band and
  remains a bearer credential until it expires. The file is written owner-only (0600, exclusively
  created, symlink refused; `--force` replaces a plain regular
  file) because it is a bearer secret until expiry: whoever
  holds it holds the token. Limits: a hand-delivered invite
  still travels out of band (the rendezvous server below is the
  in-band delivery path), both operators
  still run their side at roughly the same time inside the
  window, the reflexive address may be stale, there is no
  revocation short of not serving with that token, the token is
  not encryption, and endpoint-dependent/carrier-grade NAT may
  still fail — a relay remains the fallback.
- **Rendezvous/signaling** (`rendezvous.py`, CLI
  `rendezvous-serve [--host H] [--port P] [--tls-cert F
  --tls-key F] [--no-rate-limit]`, `rendezvous-announce
  <server> <host:port> [--minutes N]`, `rendezvous-lookup
  <server> <key>`, `rendezvous-introduce <server> <key>
  <host:port> <file> [--minutes N] [--force]`,
  `rendezvous-fetch <server> [--out-dir DIR]`) exchanges punch
  invites without out-of-band delivery for shelves that opt in.
  A **presence** (`cypherlibrary-rendezvous-presence/1`) is the
  shelf's curator key, reflexive address, an X25519 encryption
  key derived from the curator seed under a domain-separated
  hash, and a window of at most 24 hours, signed by the curator
  key; the server refuses forged, expired, future-dated,
  rolled-back, or conflicting presences, caps the table (4,096),
  prunes on expiry, and serves a presence only by exact key —
  there is no listing. An **introduction**
  (`cypherlibrary-rendezvous-introduction/1`) is an envelope
  naming the target key and window around the reader's ordinary
  signed punch invite sealed (PyNaCl `SealedBox`) to the
  presence's encryption key, so the server stores opaque
  ciphertext and learns neither token, reader address, nor
  reader key from it; queues are capped (32 per target, 4,096
  targets). Fetching requires a fresh signed proof
  (`cypherlibrary-rendezvous-fetch/1`, ±300 seconds, single-use
  nonce) from the targeted key and consumes the queue; the
  shelf unseals each envelope, checks it was addressed to this
  shelf, verifies the invite inside exactly as a hand-delivered
  file, and writes it owner-only for `punch-serve
  --reader-invite`, counting and refusing envelopes that do
  not unseal or verify. Bodies are capped (32 KiB), requests
  rate-limited, redirects refused by clients, environment
  proxies ignored, and everything is in memory — a restart
  forgets every presence. Where PyNaCl is unavailable (the
  single-file build on a bare interpreter) announce/introduce/
  fetch refuse rather than fall back to plaintext. Limits: the
  server can withhold or delay presences and introductions,
  replay a presence inside its window (stale address, bounded),
  and learns metadata (announcing keys, introduction targets,
  timing, posting addresses); posting a presence is opt-in and
  public to anyone who knows the key and asks that server;
  anyone can introduce themselves to an announced shelf, so the
  shelf checks the reader key before punching; both operators
  still punch inside the window, and endpoint-dependent/
  carrier-grade NAT may still fail — a relay remains the
  fallback.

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
skipped and counted, and snippets are single printable lines. The
scan is bounded (500 works, 64 MiB per work, 20M characters) and
reports when it stopped early; the character budget binds inside
one oversized work too, not only between works, so a single TXT
carrying more text than the whole budget is searched up to the
budget and reported truncated. Matching walks each segment in
whitespace-bounded chunks and counts distinct words per chunk, so
a work of small repeated words does not cost a Python fold per
word on every search. Extracted segments are cached in a
persistent local index (`fulltext_index.json`, format
`cypherlibrary-fulltext-index/1`: work ID, claimed format,
location/text segments, and an HMAC over all three under a random
local key in `fulltext_index.key`, owner-only and never backed up
or bundled with the index; at most 2,000 works and 20M characters,
oldest evicted, file capped at 64 MiB on load, load scan bounded
past junk entries). The index is derived data: never synced,
gossiped, or bundled, and deleting it loses only speed. A corrupt
file loads as an empty index and malformed or unauthenticated
entries are dropped individually — re-verifying the held bytes
proves the book, not that cached segments came from it, so an
entry whose HMAC does not verify under this shelf's key (planted,
edited, or pre-authentication) is never trusted and the work is
re-extracted. Whoever can read the whole shelf directory can read
the key and forge entries, as they can replace any state file. An entry is consulted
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
signature. Prepared catalog records (each weighted field's distinct
folded words, the folded tag set) are cached in memory only —
bounded at 131,072 records and 32M characters, least recently used
evicted, keyed by the exact field values they were built from so a
corrected record is never searched as its earlier self — because
re-folding and re-tokenizing every title, author, and tag on every
search made a large catalog cost seconds per reader query,
repeatably. Filters fold their own tag/author values once when
built, not once per record examined. The cache is derived data:
never persisted, synced, or bundled, and eviction loses only
speed. Honest limit: the first search over a catalog still pays to
prepare it, and a catalog whose prepared form exceeds the
character bound re-prepares its evicted tail on each search.

## 8. The local reader

The reader's interface speaks Brazilian Portuguese first — its
public is Brazilian and non-technical — with English one toggle
away on the display page (`/display`); the choice is a local
display setting (`display.json`, like text size and theme), never
signed, synced, or shared, and resetting the display never changes
it. All chrome goes through one translation layer
(`cypherlibrary/i18n.py`, English source strings with a pt-BR
catalog); dates and counts format for the chosen language. Book
content, catalog metadata, pseudonyms, and note text are never
translated — they are other people's words, shown as written. The
CLI stays English: it is the operator surface, quoted in scripts
and documentation.

The reader (`cypherlibrary/reader.py`, CLI `read`) is a local web
front end over one node's own catalog and chunks: browse, search,
a `/help` page on every page's navigation, an **Add a book**
page (`/add`) and a **Write** page (`/write`, §4A), both linked
from every page's navigation where the
owner picks a file and catalog fields and the work lands through
the identical `node.add_work` path the CLI `add` takes — same
content-addressed work, same signed record, EPUB/PDF metadata
filling blank fields, a 128 MiB cap, the uploaded filename never
used as a path, and the same per-process form token as the
progress/display forms so a cross-site form cannot stock
someone else's shelf — and, on an empty shelf, a first-run guide
naming the ways works arrive (the Add a book button, a
file/folder by command, sync from another shelf, import a bundle
or starter-commons package) with exact commands, since the
reader itself never syncs or dials anything,
every page declaring a phone viewport and a light/dark color
scheme, the stylesheet following the system's dark mode for the
reader's own chrome (a book's stated colors are still the book's),
narrow screens getting a full-width search box and images never
overflowing the column, every page carrying a skip link to its one
``main`` landmark, a labelled navigation landmark, a search box
labelled in words and not only by its placeholder, clearly visible
keyboard focus in both themes, touch-sized navigation targets, and
a forced-colours variant that yields to the system theme, and a
print stylesheet (black on white even from dark mode or pale book
text, navigation/search/progress forms omitted, headings kept
with the text after them, figures/quotations/table rows not split
where avoidable; a folded ``details`` section prints only if opened
first, as browsers decide that), all without script,
work/collection/curator pages, TXT/MD opened in place, EPUB opened
in place as plain text extracted in spine order (`epub_text`:
chapter markup is parsed only to recover its words, image
references, and internal link targets — no scripts or CSS layout;
each block keeps its kind from a fixed allowlist (paragraph,
heading level, list item, quotation, preformatted, table row), so
the reader shows the book's own structure below the chapter title
instead of flattening every block into one paragraph shape; a
table row carries its cells (header flag, per-cell segments, and
bounded ``colspan``/``rowspan`` so merged cells stay merged —
the row's grid is at most 64 columns wide with a column reserved
per cell, a rowspan is at most 1,000, and a span that is not a
plain positive integer reads as one),
empty cells keeping their column, all-empty rows dropped, at most
64 cells per row with the excess merged into the last), its plain
text is the cells joined with ``" | "``, the caption stays a
paragraph, a nested table flattens into the cell holding it
(cells joined with ``" | "``, rows with ``"; "``), an image inside
a cell follows its row in the flow, unclosed cells and rows in an
HTML-fallback chapter close the way browsers read them, and the
reader renders consecutive rows as one table in a
sideways-scrolling wrapper; a block's stated alignment survives
only as one of six allowlisted words — left, right, center,
justify, and the logical start/end, kept as stated so the
reader's browser sets them against the block's own direction
(``align="start"`` states nothing, the attribute never carried
the logical values; ``match-parent``/``justify-all`` are not
read) — whether stated inline (``text-align``/``align``) or in
the chapter's linked/embedded stylesheets, which are read inside
the archive only (a ``.css`` member the manifest does not
contradict, or manifest ``text/css``; at most 16 sheets per
chapter, 512 KiB per sheet, 4 MiB per book, 2,000 rules) and
reduced to simple element/class/id selectors under the browser
cascade (specificity, source order, ``!important``; the ``align``
attribute is a hint any rule beats) and indexed once per chapter
for lookup — same-selector rules collapsed to their winner,
the rest bucketed by property, id, and rarest class, lookups
memoised on the signature a rule can see — so a book at the
2,000-rule cap cannot make every element rescan every rule for
every property; at-rules, combinators,
pseudo-classes, and every other property are not read, alignment
inherits from a container unless the block states its own;
emphasis/position survives only as a subset of {``em``,
``strong``, ``sub``, ``sup``, ``code``, ``small``, ``s``,
``mark``, ``q``, ``abbr``, ``dfn``, ``cite``, ``kbd``,
``var``, ``ins``, ``samp``, ``upper``, ``lower``,
``capitalize``} —
``<em>``/``<i>``, ``<strong>``/``<b>``, ``<sub>``/``<sup>``,
``<code>``, ``<small>``, ``<s>``/``<del>``/``<strike>``,
``<mark>`` (highlighted text), ``<q>`` (an inline quotation;
its ``cite`` attribute is never read, and the browser shows
the quotation marks, so the plain text gains none),
``<abbr>`` (an abbreviation; its ``title`` expansion is never
read), ``<dfn>`` (the term being defined), ``<cite>`` (a cited
work's title), ``<kbd>`` (a key to press exactly), ``<var>``
(a variable), ``<ins>`` (text inserted into the work; its
``cite``/``datetime`` attributes are never read), ``<samp>``
(sample program output), a
stated CSS ``text-decoration``/``text-decoration-line`` naming
``line-through``/``underline``/``overline`` alone or combined
in any order, and ``<u>`` (``none`` switches all three lines
off; a stated line adds to an inherited one; blink is
not read, so a shorthand naming it states nothing), a
stated CSS
``text-decoration-style`` of ``double``/``dotted``/
``dashed``/``wavy`` (inline or stylesheet class under the
same cascade, or the style word in the ``text-decoration``
shorthand, the longhand winning over the shorthand;
carried as ``decoration-double``/``decoration-dotted``/
``decoration-dashed``/``decoration-wavy`` on the run, links
and table cells included, shown as the one fixed
declaration each names on the element carrying the line,
no CSS text from the book kept; carried from a container
around the prose until a nested element states its own
and restored after it, ``solid`` stated, not absent,
returning words an enclosing element drew wavy to the
plain line; the style shows only where a line is drawn,
and the shorthand's resetting of the longhands it omits
is not modelled), a stated CSS
``text-decoration-thickness`` (inline or stylesheet class
under the same cascade, or the thickness token in the
``text-decoration`` shorthand, the longhand winning over
the shorthand; a stated length/percentage converted
approximately to em — px against a 16px base, pt at
4/3px, a percentage of the font size — clamped to a sane
range and bucketed to the nearest of a few fixed steps,
carried as ``decoration-thickness-004``/``-006``/``-009``/
``-013``/``-019``/``-028`` or
``decoration-thickness-from-font`` on the run, links and
table cells included, shown as the one fixed declaration
each names on the element carrying the line, composing
with a stated style, no CSS text from the book kept;
carried from a container around the prose until a nested
element states its own and restored after it, ``auto``
stated, not absent, returning words an enclosing element
drew heavy to the usual weight; zero, negative, unitless,
non-finite, and vendor-prefixed values are not read, the
thickness shows only where a line is drawn, and the
shorthand's resetting of the longhands it omits is not
modelled), a stated CSS ``text-decoration-color``
(inline or stylesheet class under the same cascade, or
the colour token in the ``text-decoration`` shorthand,
the longhand winning over the shorthand; reduced to one
canonical colour — an allowlisted named colour,
``transparent``, or a lowercase ``#rrggbb`` hex value,
a stated ``#rgb`` expanding to it — carried as
``decoration-color:<colour>`` on the run, links and
table cells included, shown as the one fixed declaration
it names on the element carrying the line, composing
with a stated style and thickness, no CSS text from the
book kept; carried from a container around the prose
until a nested element states its own and restored
after it, ``currentcolor`` (and ``initial``) stated, not
absent, returning words an enclosing element drew in a
stated colour to the usual colour; functional colours
(``rgb()``/``hsl()``/``var()``/``url()`` and the rest),
alpha hex forms, system colours, and
``inherit``/``unset`` are not read — an unread longhand
colour states nothing while the line beside it still
shows, and a shorthand naming one states nothing; the
colour shows only where a line is drawn, and the
shorthand's resetting of the longhands it omits is not
modelled), a stated CSS ``text-decoration-skip-ink``
of ``none`` (inline or stylesheet class under the same
cascade; carried as ``decoration-skip-ink-none`` on the
run, links and table cells included, shown as the one
fixed declaration it names on the element carrying the
line, composing with a stated style, thickness, and
colour, no CSS text from the book kept; carried from a
container around the prose until a nested element
states its own and restored after it, ``auto`` stated,
not absent, returning words an enclosing element drew
through descenders to the usual breaking around them;
``all``/``inherit``/``unset``/``initial``, functional
values (``var()``/``calc()``/``url()`` and the rest),
and vendor-prefixed spellings are not read — an unread
value states nothing while the line beside it still
shows; the choice shows only where a line is drawn,
and the ``text-decoration`` shorthand names no
skip-ink choice, so it states nothing about it), a
stated CSS ``text-underline-offset`` (inline or
stylesheet class under the same cascade; a stated
length in em/rem/px/pt or percentage converted
approximately to em — px against a 16px base, pt at
4/3px, a percentage of the font size — rounded to
the nearest hundredth and kept only between -0.5em
and 1em inclusive, a negative offset honoured within
that bound as CSS allows, a unitless zero carried as
``0em``; carried as
``decoration-underline-offset:<offset>`` on the run,
links and table cells included, shown as the one
fixed declaration it names on the element carrying
the line, composing with a stated style, thickness,
colour, and skip-ink choice, no CSS text from the
book kept; carried from a container around the prose
until a nested element states its own and restored
after it, ``auto`` stated, not absent, returning
words an enclosing element set at a stated distance
to the usual distance; a stated offset beyond either
bound, unitless nonzero, ``from-font``,
``inherit``/``unset``/``initial``, functional values
(``calc()``/``var()``/``url()`` and the rest),
non-finite amounts, and vendor-prefixed spellings
are not read — an unread value states nothing while
the line beside it still shows; the offset shows
only where an underline is drawn, the stated
distance is approximated never kept exactly, and the
``text-decoration`` shorthand names no offset, so it
states nothing about it), a stated CSS
``text-underline-position`` (inline or stylesheet
class under the same cascade; kept only as an
allowlisted keyword or keyword pair —
``under``/``left``/``right`` alone or ``under
left``/``under right`` — in canonical single-spaced
lowercase form, however the book spaced or cased it;
carried as
``decoration-underline-position:<position>`` on the
run, links and table cells included, shown as the
one fixed declaration it names on the element
carrying the line, composing with a stated style,
thickness, colour, skip-ink choice, and offset, no
CSS text from the book kept; carried from a
container around the prose until a nested element
states its own and restored after it, ``auto``
stated, not absent, returning words an enclosing
element set on a stated side to the usual side;
``from-font``, ``inherit``/``unset``/``initial``,
functional values (``var()``/``calc()``/``url()``
and the rest), a keyword named twice, a pair the
property does not allow, and vendor-prefixed
spellings are not read — an unread value states
nothing while the line beside it still shows; the
position shows only where an underline is drawn,
the font's own preferred position is never kept,
and the ``text-decoration`` shorthand names no
position, so it states nothing about it), a stated
CSS ``text-emphasis-style`` (inline or stylesheet
class under the same cascade; kept only as an
allowlisted fill and/or shape keyword —
``filled``/``open`` and/or ``dot``/``circle``/
``double-circle``/``triangle``/``sesame`` — in
canonical single-spaced lowercase form, the fill
before the shape however the book ordered or cased
them, a bare fill or bare shape kept as stated
with the omitted half left to the browser;
carried as ``emphasis-style:<style>`` on the run,
links and table cells included, shown as the one
fixed declaration it names, no CSS text from the
book kept; carried from a container around the
prose until a nested element states its own and
restored after it, ``none`` stated, not absent,
returning words an enclosing element set with
emphasis marks to no marks; the style tokens of
the ``text-emphasis`` shorthand state it too), a
stated CSS ``text-emphasis-color`` (inline or
stylesheet class under the same cascade; kept only
as a canonical allowlisted named colour,
``transparent``, or a ``#rrggbb`` hex value, a
stated ``#rgb`` expanding to it, in the same
bounded subset the decoration colour is read in;
carried as ``emphasis-color:<colour>`` on the run,
links and table cells included, shown as the one
fixed declaration it names, no CSS text from the
book kept; carried from a container around the
prose until a nested element states its own and
restored after it, ``currentcolor``/``initial``
stated, not absent, returning marks an enclosing
element drew in a stated colour to the usual
colour; the colour token of the ``text-emphasis``
shorthand states it too, the shorthand resetting
the style and colour longhands together — an
omitted style stating ``none``, an omitted colour
stating ``currentcolor`` — so declaration order
decides between a shorthand and a longhand beside
it, inline and in a stylesheet block alike, an
``!important`` declaration winning wherever it
sits; the string form, ``inherit``/``unset``/
``initial`` (the shorthand whole), functional
values (``rgb()``/``hsl()``/``var()``/``url()``
and the rest), alpha hex forms, system colours, a
fill or shape named twice, ``none`` beside another
keyword, and vendor-prefixed spellings are not
read — an unread value states nothing while the
words beside it still show, and a shorthand naming
one states nothing at all), a stated CSS
``text-emphasis-position`` (inline or stylesheet
class under the same cascade; kept only as an
allowlisted keyword or keyword pair —
``over``/``under`` alone or before
``right``/``left`` — in canonical single-spaced
lowercase form, the vertical keyword before the
horizontal one however the book ordered or cased
them, a bare ``over``/``under`` kept as stated
with the omitted half left to the browser;
carried as ``emphasis-position:<position>`` on
the run, links and table cells included, shown
as the one fixed declaration it names, no CSS
text from the book kept; carried from a container
around the prose until a nested element states
its own and restored after it, a stated ``over``
taking an enclosing ``under`` away; the
``text-emphasis`` shorthand names no position, so
it neither states nor resets it; a bare
``right``/``left``, ``none``, the string form,
``inherit``/``unset``/``initial``, functional
values (``var()``/``calc()``/``url()`` and the
rest), a keyword named twice, a pair the property
does not allow, an extra keyword, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show at the position already
carried; the position shows only where marks are
drawn, but it is carried wherever stated), a stated CSS ``color`` (inline or
stylesheet class under the same cascade; kept only as a
canonical allowlisted named colour or a ``#rrggbb`` hex value,
a stated ``#rgb`` expanding to it, in the same bounded subset
the decoration colour is read in except that ``transparent``
is never kept, so stated words cannot be made invisible;
carried as ``text-color:<colour>`` on the run, links and table
cells included, shown as the one fixed declaration it names,
no CSS text from the book kept; carried from a container
around the prose until a nested element states its own and
restored after it, a stated ``initial`` returning the words to
the usual colour; ``currentcolor``/``inherit``/``unset`` keep
the enclosing colour, functional colours, alpha hex forms, and
system colours are not read — an unread value states nothing
while the words beside it still show in the colour already
carried; a colour stated on the chapter's html/body is the
page's own and is not read, and the colour kept is the book's
as stated, which may contrast poorly with the reader's theme,
display settings unchanged), and a stated CSS
``vertical-align`` of ``super``/``sub``/``baseline`` (inline or
stylesheet class, same cascade as alignment; lengths,
percentages, and table-cell values are not read; a stated
position wins over the tag's default and any inherited one,
``baseline`` returning the run to the line), and stated CSS
``font-style``/``font-weight`` (``italic``/``oblique`` and
``bold``/``bolder``/600-900 switch ``em``/``strong`` on,
``normal`` and numeric weights below 600 switch them off over
a tag or inheritance, same cascade; ``lighter``, an
``oblique`` angle, and a variable-font weight are not read),
and a stated CSS ``text-transform`` of ``uppercase``/
``lowercase``/``capitalize`` (``none`` returns words to their
own casing over inheritance; ``full-width`` is not read; shown,
not rewritten, so plain text keeps the author's casing), and
a stated CSS ``font-variant``/``font-variant-caps`` of
``small-caps``/``all-small-caps`` (``normal`` switches it
off over inheritance; the other caps values are not read;
shown, not rewritten, the same way), and a stated CSS
``font-variant-numeric`` (inline or stylesheet class under
the same cascade; lining/oldstyle figures,
proportional/tabular digits, diagonal/stacked fractions,
``ordinal``, and ``slashed-zero`` — at most one from each
pair, carried as ``numeric:<setting>`` on the run, links
and table cells included, in canonical order however the
book ordered them, shown as the one fixed declaration it
names, no CSS text from the book kept; carried from a
container around the prose until a nested element states
its own and restored after it, a stated ``normal``
returning the numbers to the usual figures;
``inherit``/``unset``, a conflicting or duplicated
keyword, ``normal`` beside another keyword, and
functional values are not read — an unread value states
nothing while the numbers beside it still show with the
setting already carried), and a stated CSS
``font-variant-ligatures`` (inline or stylesheet class
under the same cascade; common/discretionary/historical
ligatures and contextual alternates, each stated on or
off — at most one from each pair, carried as
``ligatures:<setting>`` on the run, links and table
cells included, in canonical order however the book
ordered them, shown as the one fixed declaration it
names, no CSS text from the book kept; carried from a
container around the prose until a nested element
states its own and restored after it, a stated ``none``
switching every ligature off and riding as stated, a
stated ``normal`` returning the words to the usual
joining; ``inherit``/``unset``/``initial``, a
conflicting or duplicated keyword, ``normal`` or
``none`` beside another keyword, and functional values
are not read — an unread value states nothing while the
words beside it still show with the setting already
carried), and a stated CSS
``font-variant-position`` (inline or stylesheet class
under the same cascade; ``sub``/``super`` only, the
marker or index set with the font's own subscript or
superscript forms, carried as
``variant-position:<position>`` on the run, links and
table cells included, shown as the one fixed
declaration it names, no CSS text from the book kept;
carried from a container around the prose until a
nested element states its own and restored after it,
a stated ``normal`` returning the words to the usual
baseline; ``inherit``/``unset``/``initial``, a
multiple keyword, ``normal`` beside another keyword,
and functional values are not read — an unread value
states nothing while the words beside it still show
with the position already carried), and a stated CSS
``font-variant-east-asian`` (inline or stylesheet
class under the same cascade; a JIS or
simplified/traditional variant, full/proportional
width, and ``ruby`` forms — at most one variant and
one width beside ``ruby``, carried as
``east-asian:<setting>`` on the run, links and
table cells included, in canonical variant, width,
ruby order however the book ordered them, shown as
the one fixed declaration it names, no CSS text
from the book kept; carried from a container around
the prose until a nested element states its own
and restored after it, a stated ``normal``
returning the words to the usual forms;
``inherit``/``unset``/``initial``, two variants or
two widths, a duplicated keyword, ``normal``
beside another keyword, and functional values are
not read — an unread value states nothing while
the words beside it still show with the setting
already carried), and a stated CSS
``font-variant-alternates`` (inline or stylesheet
class under the same cascade; ``historical-forms``
alone, or ``stylistic``/``styleset``/
``character-variant``/``swash``/``ornaments``/
``annotation`` forms — at most one of each
function, carried as ``alternates:<setting>`` on
the run, links and table cells included, in
canonical function order however the book ordered
them, each feature-value name a strictly bounded
identifier (ASCII letters, digits, hyphen,
underscore; not starting with a digit; 32
characters at most; at most eight names in a
list) keeping its stated case, shown as the one
fixed declaration it names, no CSS text from the
book kept; carried from a container around the
prose until a nested element states its own and
restored after it, a stated ``normal`` returning
the words to the usual forms;
``inherit``/``unset``/``initial``/``revert``,
``historical-forms`` or ``normal`` beside another
value, a function or name twice, an overlong or
overfull name, and other functional values are
not read — an unread value states nothing while
the words beside it still show with the setting
already carried), the
``font-variant`` shorthand stating the caps, numeric,
ligature, position, east-asian, and alternates
longhands together and resetting the ones it omits
(``normal`` alone stating ``normal`` for all six,
``none`` alone stating ligatures off with the
other five reset; ``historical-forms`` its one
alternates token, a functional alternates value
there stating nothing at all), declaration order and
``!important`` deciding per longhand inline
and in a stylesheet block alike, a shorthand naming
another sub-property (the other caps values)
stating nothing at all and its
resetting of those sub-properties not modelled, and
a stated CSS ``font-kerning`` (inline or stylesheet
class under the same cascade; ``normal``/``none``
only, the font's own letter-pair spacing stated on
or off, carried as ``kerning:<setting>`` on the
run, links and table cells included, shown as the
one fixed declaration it names, no CSS text from
the book kept; carried from a container around the
prose until a nested element states its own and
restored after it, a stated ``auto`` returning the
words to the usual setting;
``inherit``/``unset``/``initial``/``revert``, a
multiple keyword, ``auto`` beside another keyword,
quoted and functional values, and vendor-prefixed
spellings are not read — an unread value states
nothing while the words beside it still show with
the setting already carried; kerning is no part of
the ``font-variant`` shorthand, so that shorthand
neither states nor resets it, and the ``font``
shorthand is not read, so its resetting of kerning
is not modelled), and a stated CSS ``text-justify``
(inline or stylesheet class under the same cascade;
``inter-word``/``inter-character``/``none`` only, how
a justified line's extra space is spread — between
words, between characters, or not at all — carried
as ``text-justify:<setting>`` on the run, links and
table cells included, shown as the one fixed
declaration it names, no CSS text from the book
kept; carried from a container around the prose
until a nested element states its own and restored
after it, a stated ``auto`` — the initial setting,
which a stated ``initial`` also states — returning
the words to the usual spreading, while
``inherit``/``unset`` state nothing and keep the
enclosing setting; a multiple keyword, ``auto``
beside another keyword, ``revert``, quoted and
functional values, and vendor-prefixed spellings are
not read — an unread value states nothing while the
words beside it still show with the setting already
carried; the setting only spreads space a justified
line already has, so on a run the reader does not
justify it changes nothing shown), and a stated CSS
``line-break`` (inline or stylesheet class under
the same cascade; ``loose``/``normal``/``strict``/
``anywhere`` only, how strictly the book breaks
its CJK lines — loosely, by the usual rules,
strictly, or around any character — carried as
``line-break:<setting>`` on the run, links and
table cells included, shown as the one fixed
declaration it names, no CSS text from the book
kept; carried from a container around the prose
until a nested element states its own and restored
after it, a stated ``auto`` — the initial setting,
which a stated ``initial`` also states — returning
the words to the usual breaking, while
``inherit``/``unset`` state nothing and keep the
enclosing setting; a multiple keyword, ``auto``
beside another keyword, ``revert``, quoted and
functional values, and vendor-prefixed spellings
are not read — an unread value states nothing
while the words beside it still show with the
setting already carried; the setting only governs
where a line may break, so on a run the browser
does not break by CJK rules it may change nothing
shown), and a stated CSS
``hanging-punctuation`` (inline or stylesheet
class under the same cascade;
``first``/``allow-end``/``force-end``/``last``
in canonical combination only, at most one of
``allow-end``/``force-end``, whether punctuation
hangs outside the margin — an opening mark at a
line's start, a closing mark at its end, a stop
or comma at its end when it fits or always —
carried as ``hanging-punctuation:<tokens>`` on
the run, links and table cells included, shown
as the one fixed declaration it names, no CSS
text from the book kept; carried from a
container around the prose until a nested
element states its own and restored after it, a
stated ``none`` — the initial setting, which a
stated ``initial`` also states — returning the
words to the usual margins, while
``inherit``/``unset`` state nothing and keep the
enclosing setting; a conflicting or duplicated
keyword, ``none`` beside another keyword,
``revert``, quoted and functional values, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the setting already
carried; the setting only moves punctuation at
a line's edge, so in a browser without support
for it the words keep the usual margins), and a
stated CSS ``font-synthesis`` (inline or
stylesheet class under the same cascade; ``none``
or ``weight``/``style``/``small-caps``/
``position`` in canonical combination only, or
its ``font-synthesis-weight``/``-style``/
``-small-caps``/``-position`` longhands stating
one component (``auto``/``none``) at a time, the
shorthand resetting every component it omits so
declaration order decides between a shorthand
and a longhand beside it and each longhand
cascading on its own across the inline style
and the sheets — whether the browser may fake a
missing bold, italic, small-caps, or
sub/superscript face — carried as
``font-synthesis:<tokens>`` on
the run, links and table cells included, shown
as the one fixed declaration it names, no CSS
text from the book kept; carried from a
container around the prose until a nested
element states its own and restored after it, a
stated ``weight style`` — the initial setting,
which a stated ``initial`` also states —
returning the words to the usual faking, a
longhand's ``initial`` stating its own initial
component, while ``inherit``/``unset`` state
nothing and keep the enclosing component; a
duplicated keyword,
``none`` beside another keyword, ``revert``,
quoted and functional values, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the setting already
carried; the setting only governs faces the
reader's font lacks, so where the real face
exists it changes nothing shown), and a stated
CSS ``text-wrap`` (inline or stylesheet class
under the same cascade; ``nowrap``/``balance``/
``pretty``/``stable`` only, or its
``text-wrap-mode``/``text-wrap-style`` longhands
stating the mode (``wrap``/``nowrap``) and the
style (``auto``/``balance``/``pretty``/
``stable``) one component at a time, the
shorthand resetting the component it omits so
declaration order decides between a shorthand
and a longhand beside it and each longhand
cascading on its own across the inline style
and the sheets — how the book breaks its lines:
a heading or label kept on one line, a heading's
lines evened out, kinder breaks in a paragraph,
breaks kept put as content changes — carried as
``text-wrap:<setting>`` on the run
(``nowrap-balance``/``nowrap-pretty``/
``nowrap-stable`` for a no-wrap mode carrying a
stated style under it, so a nested passage
stating the mode back to ``wrap`` alone finds
the style still there), links and table cells
included, shown as the fixed declaration(s) it
names, no CSS text from the book kept; carried
from a container around the prose until a nested
element states its own component and restored
after it, a stated ``wrap`` with ``auto`` — the
initial pair, which a stated ``initial`` also
states, for the shorthand both components at
once and for a longhand its own — returning the
words to the usual wrapping, while
``inherit``/``unset`` state nothing and keep the
enclosing component; a combined two-keyword
statement, a keyword twice, a keyword of the
other component, ``revert``, quoted and
functional values, and vendor-prefixed spellings
are not read — an unread value
states nothing while the words beside it still
show with the setting already carried; the
``white-space`` shorthand's resetting of the
wrap mode is not modelled, and the setting only
chooses where lines break, so ``balance``/
``pretty``/``stable`` change nothing shown in a
browser without support for them), and a stated
CSS ``font-optical-sizing`` (inline or
stylesheet class under the same cascade;
``auto``/``none`` only, whether the browser may
adjust the glyph shapes for the size they are
set at — stated on, or stated off for display
type the adjustment would distort — carried as
``font-optical-sizing:<setting>`` on the run,
links and table cells included, shown as the
one fixed declaration it names, no CSS text
from the book kept; carried from a container
around the prose until a nested element states
its own and restored after it, a stated
``auto`` — the initial setting, which a stated
``initial`` also states — and a stated ``none``
each riding as stated over inheritance, while
``inherit``/``unset`` state nothing and keep
the enclosing setting; a multiple keyword, a
keyword twice, ``revert``, quoted and
functional values, and vendor-prefixed
spellings are not read — an unread value states
nothing while the words beside it still show
with the setting already carried; the ``font``
shorthand is not read, so its resetting of
optical sizing is not modelled, and a stated
variation axis is not read either; the setting
only governs glyph shapes a font can adjust
for size, so where the reader's font has no
such adjustment it changes nothing shown),
and a stated CSS ``font-variant-emoji`` (inline
or stylesheet class under the same cascade;
``normal``/``text``/``emoji``/``unicode`` only,
which presentation the book asks for characters
that have both a text and an emoji form — the
heart or copyright sign set as text, or as
emoji, or as the character's own Unicode data
prefers — carried as
``font-variant-emoji:<setting>`` on the run,
links and table cells included, shown as the
one fixed declaration it names, no CSS text
from the book kept; carried from a container
around the prose until a nested element states
its own and restored after it, a stated
``normal`` — the initial setting, which a
stated ``initial`` also states — and a stated
``text``/``emoji``/``unicode`` each riding as
stated over inheritance, while
``inherit``/``unset`` state nothing and keep
the enclosing setting; a multiple keyword, a
keyword twice, ``revert``, quoted and
functional values, and vendor-prefixed
spellings are not read — an unread value states
nothing while the words beside it still show
with the setting already carried; the
``font-variant`` shorthand's own emoji keywords
and its resetting of this setting are not
modelled, and neither is the ``font``
shorthand's resetting of it; the setting only
governs characters with both a text and an
emoji presentation, so elsewhere, and in a
browser without support for the property, it
changes nothing shown), and a stated CSS
``text-rendering`` (inline or stylesheet class
under the same cascade; ``auto``/
``optimizeSpeed``/``optimizeLegibility``/
``geometricPrecision`` only, in canonical
camelCase however the book cased it, how the
book asks the browser to trade speed against
legibility or geometric precision when it sets
the words — the display heading set for
geometric precision, the dense passage set for
legibility, the label set for speed — carried
as ``text-rendering:<setting>`` on the run,
links and table cells included, shown as the
one fixed declaration it names, no CSS text
from the book kept; carried from a container
around the prose until a nested element states
its own and restored after it, a stated
``auto`` — the explicit reset back to the
browser's own choice — and a stated
``optimizeSpeed``/``optimizeLegibility``/
``geometricPrecision`` each riding as stated
over inheritance, while
``inherit``/``initial``/``unset`` state
nothing and keep the enclosing setting; a
multiple keyword, a keyword twice, ``revert``,
quoted and functional values, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the setting already
carried; the setting only hints how the
browser sets the words, so where it has no
such trade-off to make, and in a browser
without support for the property, it changes
nothing shown), and a stated CSS
``ruby-position`` (inline or stylesheet class
under the same cascade; ``under``/
``inter-character``/``over left``/``over
right``/``under left``/``under right`` only, in
canonical order however the book ordered or
cased them, where the book sets a ruby
annotation against its base — below it, between
its characters, or over/under with a stated
side — carried as ``ruby-position:<position>``
on the run, links and table cells included,
shown as the one fixed declaration it names on
the run and on the rebuilt ruby group, no CSS
text from the book kept; carried from a
container around the prose until a nested
element states its own and restored after it, a
stated ``over`` alone — the initial position, a
stated ``initial`` stating the same — riding
unstated as the reset back over the base and
each other position riding as stated over
inheritance, while ``inherit``/``unset`` state
nothing and keep the enclosing position; a
multiple keyword, a keyword twice, a lone
``left``/``right``, ``inter-character`` beside
a side, ``revert``, quoted and functional
values, and vendor-prefixed spellings are not
read — an unread value states nothing while the
words beside it still show with the position
already carried; the position only places a
ruby annotation the book itself states, no
annotation is invented, so elsewhere, and in a
browser without ruby layout support for it, it
changes nothing shown), and a stated CSS
``ruby-align`` (inline or stylesheet class
under the same cascade; ``start``/``center``/
``space-between`` only, however the book cased
them, how the book spreads a ruby annotation
against its base when their lengths differ —
flush with the start, centred, or spread to
the edges — carried as
``ruby-align:<alignment>`` on the run, links
and table cells included, shown as the one
fixed declaration it names on the run and on
the rebuilt ruby group, no CSS text from the
book kept; carried from a container around
the prose until a nested element states its
own and restored after it, a stated
``space-around`` — the initial alignment, a
stated ``initial`` stating the same — riding
unstated as the reset back to the usual
spacing around the annotation and each other
alignment riding as stated over inheritance,
while ``inherit``/``unset`` state nothing and
keep the enclosing alignment, and ``normal``
is not a ruby alignment; a multiple keyword,
a keyword twice, ``revert``, quoted and
functional values, and vendor-prefixed
spellings are not read — an unread value
states nothing while the words beside it
still show with the alignment already
carried; the alignment only spreads a ruby
annotation the book itself states, no
annotation is invented, so elsewhere, and in
a browser without ruby layout support for
it, it changes nothing shown), and a stated CSS
``ruby-overhang`` (inline or stylesheet class
under the same cascade; ``none`` only, however
the book cased it, whether the book lets a ruby
annotation wider than its base overhang the
words beside it — carried as
``ruby-overhang:<value>`` on the run, links
and table cells included, shown as the one
fixed declaration it names on the run and on
the rebuilt ruby group, no CSS text from the
book kept; carried from a container around
the prose until a nested element states its
own and restored after it, a stated ``auto`` —
the initial value, a stated ``initial`` stating
the same — riding unstated as the reset back
to letting the annotation overhang and
``none`` riding as stated over inheritance,
while ``inherit``/``unset`` state nothing and
keep the enclosing value, and ``normal`` is
not a ruby overhang; a multiple keyword, a
keyword twice, ``revert``, quoted and
functional values, and vendor-prefixed
spellings are not read — an unread value
states nothing while the words beside it
still show with the value already carried; the
value only bounds a ruby annotation the book
itself states, no annotation is invented, so
elsewhere, and in a browser without ruby
layout support for it, it changes nothing
shown), and a stated CSS
``ruby-merge`` (inline or stylesheet class
under the same cascade; ``separate`` or
``collapse``, however the book cased it,
whether the book keeps each ruby annotation
with its own base or lets annotations over
neighbouring bases merge into one — carried as
``ruby-merge:<value>`` on the run, links
and table cells included, shown as the one
fixed declaration it names on the run and on
the rebuilt ruby group, no CSS text from the
book kept; carried from a container around
the prose until a nested element states its
own and restored after it, a stated ``auto`` —
the initial value, a stated ``initial`` stating
the same — riding unstated as the reset back
to leaving the grouping to the browser and
``separate``/``collapse`` riding as stated over
inheritance, while ``inherit``/``unset`` state
nothing and keep the enclosing value, and
``normal``/``none`` are not ruby merges; a
multiple keyword, a keyword twice, ``revert``,
quoted and functional values, escapes, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the value already
carried; the value only groups a ruby
annotation the book itself states, no
annotation is invented, so elsewhere, and in
a browser without ruby layout support for it,
it changes nothing shown), and a stated CSS
``tab-size`` (inline or stylesheet class under
the same cascade; how wide a tab character is
set, as a ``pre``/code block states it — a
plain non-negative number up to 64, or a length
in px up to 512, em/rem up to 32, or ch up to
64, canonicalised however the book wrote it —
carried as ``tab-size:<size>`` on the run,
links and table cells included, shown as the
one fixed declaration it names, no CSS text
from the book kept; carried from a container
around the prose until a nested element states
its own and restored after it, a stated ``8``
— the initial size, a stated ``normal``/
``initial`` stating the same — riding unstated
as the reset back to the usual tab width and
each other size riding as stated over
inheritance, while ``inherit``/``unset`` state
nothing and keep the enclosing size; a
negative or over-bound size, a size beside
another, a size twice, ``revert``, quoted and
functional values, other units, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the size already
carried; the size only widens or narrows tab
characters the book itself states, no tab is
invented, so where a passage has none it
changes nothing shown), and a stated CSS
``caption-side`` (inline or stylesheet class
under the same cascade; which side of its
table the book places the table caption on —
only ``top``/``bottom`` read, the sides the
current CSS table model states, the older
``left``/``right`` sides not read — carried
as ``caption-side:<side>`` on the run, links
and table cells included, shown as the one
fixed declaration it names, no CSS text from
the book kept; carried from a container
around the prose until a nested element
states its own and restored after it, a
stated ``top`` — the initial side, a stated
``initial`` stating the same — riding
unstated as the reset back above the table
and ``bottom`` riding as stated over
inheritance, while ``inherit``/``unset``
state nothing and keep the enclosing side; a
keyword beside another, a keyword twice,
``revert``, quoted and functional values, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the side already
carried; the side only places a table caption
the book itself states, no caption is
invented, and this reader rebuilds a caption
as a paragraph of its own outside the table
grid, so the carried side does not move it
in the current layout), and a stated CSS
``empty-cells`` (inline or stylesheet class
under the same cascade; whether the borders
and backgrounds of the book's empty table
cells are shown — only ``show``/``hide``
read, the values the CSS table model states
— carried as ``empty-cells:<value>`` on the
run, links and table cells included, shown
as the one fixed declaration it names, no
CSS text from the book kept; carried from a
container around the prose until a nested
element states its own and restored after
it, a stated ``show`` — the initial value, a
stated ``initial`` stating the same — riding
unstated as the reset back to shown and
``hide`` riding as stated over inheritance,
while ``inherit``/``unset`` state nothing
and keep the enclosing value; a keyword
beside another, a keyword twice, ``revert``,
quoted and functional values, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the value already
carried; the value only governs empty table
cells the book itself states, no cell is
invented, and an empty cell carries no run
of words for it to ride on, so the carried
value does not hide any cell's borders or
background in the current layout), and a
stated CSS ``border-collapse`` (inline or
stylesheet class under the same cascade;
whether adjoining table cell borders are
merged into one — only
``separate``/``collapse`` read, the values
the CSS table model states — carried as
``border-collapse:<value>`` on the run,
links and table cells included, shown as
the one fixed declaration it names, no CSS
text from the book kept; carried from a
container around the prose until a nested
element states its own and restored after
it, a stated ``separate`` — the initial
value, a stated ``initial`` stating the
same — riding unstated as the reset back
to kept apart and ``collapse`` riding as
stated over inheritance, while
``inherit``/``unset`` state nothing and
keep the enclosing value; a keyword beside
another, a keyword twice, ``revert``,
quoted and functional values, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the value already
carried; the value only governs table cell
borders the book itself states, no border
is invented, and this reader's own table
layout collapses borders by default, the
carried value riding on the run's span, so
a stated ``separate`` does not separate
the table's borders in the current
layout), and a stated CSS ``table-layout``
(inline or stylesheet class under the same
cascade; how the book's table column
widths are sized — only ``auto``/``fixed``
read, the values the CSS table model
states — carried as
``table-layout:<value>`` on the run, links
and table cells included, shown as the one
fixed declaration it names, no CSS text
from the book kept; the property does not
inherit, so the value rides the runs
inside the element stating it until that
element closes and the enclosing value
resumes, as a stated ``float`` does, a
stated ``auto`` — the initial value, a
stated ``initial`` stating the same —
riding unstated as the reset back to
sizing by the cells' contents and
``fixed`` riding as stated, while
``inherit``/``unset`` state nothing and
keep the value already carried; a keyword
beside another, a keyword twice,
``revert``, quoted and functional values,
and vendor-prefixed spellings are not read
— an unread value states nothing while the
words beside it still show with the value
already carried; this reader rebuilds
tables in its own grid and the carried
value rides on the run's span, so a stated
``fixed`` only governs column sizing where
the browser applies it to the rebuilt
table, and does not by itself size that
table's columns in the current layout),
and a stated CSS ``border-spacing`` (inline or
stylesheet class under the same cascade; how far
apart adjoining table cell borders sit when they
are kept separate — only one canonical bounded
length, or a horizontal and a vertical one,
read: px up to 512, em/rem up to 32, ch up to
64, or a unitless ``0``, the stated arity kept
even when both lengths are equal — carried as
``border-spacing:<value>`` on the run, links and
table cells included, shown as the one fixed
declaration it names, no CSS text from the book
kept; carried from a container around the prose
until a nested element states its own and
restored after it, a stated ``0`` — the initial
value, a stated ``initial`` stating the same —
riding unstated as the reset back to no spacing
and a stated spacing riding as stated over
inheritance, while ``inherit``/``unset`` state
nothing and keep the enclosing value; a
negative, over-bound, or unitless-nonzero
length, a percentage, more than two lengths,
``revert``, quoted and functional values, and
vendor-prefixed spellings are not read — an
unread value states nothing while the words
beside it still show with the value already
carried; this reader rebuilds tables with
``border-collapse: collapse`` by default, where
spacing has no effect, and the carried value
rides on the run's span, so it does not space
the rebuilt table's cells in the current layout;
no spacing is invented),
and a stated CSS ``list-style-position``
(inline or stylesheet class under the same
cascade; where a list item's marker sits —
``inside`` flowing with the item's text,
``outside`` hanging beside it — only that one
allowlisted keyword read — carried as
``list-style-position:<value>`` on the run,
links, table cells, and list items included,
shown as the one fixed
``list-style-position:inside`` declaration, no
CSS text from the book kept; carried from a
container around the prose until a nested
element states its own and restored after it,
a stated ``outside`` — the initial value, a
stated ``initial`` stating the same — riding
unstated as the reset back to the hanging
marker and a stated ``inside`` riding as
stated over inheritance, while
``inherit``/``unset`` state nothing and keep
the enclosing value; a keyword beside
another, a keyword twice, ``revert``, quoted
and functional values, and vendor-prefixed
spellings are not read — an unread value
states nothing
while the words beside it still show with the
value already carried; this reader rebuilds
lists in its own markup and the carried value
rides on the run's span, so it may not move
the rebuilt marker in the current layout; no
marker is invented; the ``list-style``
shorthand states the position together with
the marker style, expanded to the
``list-style-type`` and
``list-style-position`` longhands in
declaration order, inline and in a stylesheet
block alike, so a later shorthand overrides
an earlier longhand and a later longhand
overrides the shorthand's component beside
it, an ``!important`` declaration winning
wherever it sits; components may come in any
order, an omitted type stating ``disc`` and
an omitted position stating ``outside`` —
the initial values, a stated ``initial``
stating that same pair — and a ``none``
setting whichever of the type and the image
is not otherwise stated, as CSS states it,
while an image other than ``none`` (a
``url()`` never fetched or emitted), a marker
style outside the allowlist, a component
twice, and ``inherit``/``unset``/``revert``
as the whole shorthand state nothing at all),
and a stated CSS ``text-overflow``
(inline or stylesheet class under the same
cascade; how text cut off where it
overflows its box is marked — ``ellipsis``
with an ellipsis, ``clip`` cut plain —
only that one allowlisted keyword read —
carried as ``text-overflow:<value>`` on
the run, links, table cells, and list
items included, shown as the one fixed
``text-overflow:ellipsis`` declaration, no
CSS text from the book kept; carried from
a container around the prose until a
nested element states its own and restored
after it, a stated ``clip`` — the initial
value, a stated ``initial`` stating the
same — riding unstated as the reset back
to the plain cut and a stated ``ellipsis``
riding as stated, while ``inherit``/
``unset`` state nothing and keep the value
already carried, as the property does not
inherit; a keyword beside another (the
two-value form included), a keyword twice,
a quoted string value, ``revert``, quoted
and functional values, and vendor-prefixed
spellings are not read — an unread value
states nothing while the words beside it
still show with the value already carried,
and the book's own truncation string is
never emitted; the value only has visual
effect when content overflows a
non-wrapping box, which this reader's
rebuilt wrapping layout generally does not
produce, so it may not visibly truncate
anything; no truncation is invented),
and a stated CSS ``font-size-adjust``
(inline or stylesheet class under the
same cascade; the x-height ratio the
book asks a fallback font to be scaled
to, so the text stays legible when the
first-choice font is missing — only that
one canonical bounded number from 0 to
2, or ``from-font``, read — carried as
``font-size-adjust:<value>`` on the run,
links, table cells, and list items
included, shown as the one fixed
``font-size-adjust`` declaration it
names, no CSS text from the book kept;
inherited from a container around the
prose until a nested element states its
own and restored after it, a stated
``none`` — the initial value, a stated
``initial`` stating the same — riding
unstated as the reset back to no scaling
and a stated number or ``from-font``
riding as stated, while ``inherit``/
``unset`` state nothing and keep the
enclosing value, as the property
inherits; a negative or over-bound
number, a percentage, a unit, an
exponent form, a metric-named form, a
value beside another, a value twice,
``revert``, quoted and functional
values, and vendor-prefixed spellings
are not read — an unread value states
nothing while the words beside it still
show with the value already carried, and
the ``font`` shorthand's resetting of
the value is not modelled; the value
only scales a fallback font the browser
substitutes, so where the browser lacks
support for it (``from-font`` is the
newer value) or the stated ratio already
matches the font in use, it changes
nothing shown; no font is invented or
kept),
and a stated CSS ``text-spacing-trim``
(inline or stylesheet class under the
same cascade; how much of the built-in
spacing around CJK fullwidth punctuation
the book asks the browser to trim — only
that one allowlisted keyword, ``normal``,
``space-all``, ``space-first``,
``trim-start``, ``trim-both``, or
``trim-all``, lowercase however the book
cased it, read — carried as
``text-spacing-trim:<value>`` on the run,
links, table cells, and list items
included, shown as the one fixed
``text-spacing-trim`` declaration it
names, no CSS text from the book kept;
inherited from a container around the
prose until a nested element states its
own and restored after it, a stated
``normal`` — the initial value, a stated
``initial`` stating the same — riding as
stated as the explicit reset, while
``inherit``/``unset`` state nothing and
keep the enclosing value, as the property
inherits; a keyword beside another, a
keyword twice, ``revert``, quoted and
functional values, and vendor-prefixed
spellings are not read — an unread value
states nothing while the words beside it
still show with the value already
carried, and no shorthand is read as
resetting it; the value only governs CJK
fullwidth punctuation, so elsewhere — and
in a browser without support for the
property — it changes nothing shown),
and a stated CSS ``text-autospace``
(inline or stylesheet class under the
same cascade; whether the browser puts
a small automatic space between CJK
ideographs and neighbouring Latin
letters, digits, or punctuation — only
``no-autospace``, or the allowlisted
tokens ``ideograph-alpha``,
``ideograph-numeric``, and
``punctuation`` in that canonical
order, each at most once, however the
book ordered or cased them, read —
carried as ``text-autospace:<value>``
on the run, links, table cells, and
list items included, shown as the one
fixed ``text-autospace`` declaration
it names, no CSS text from the book
kept; inherited from a container
around the prose until a nested
element states its own and restored
after it, a stated ``normal`` — the
initial value, a stated ``initial``
stating the same — riding unstated as
the explicit reset, while
``inherit``/``unset`` state nothing
and keep the enclosing value, as the
property inherits; a token twice,
``normal`` or ``no-autospace`` beside
another token, ``revert``, quoted and
functional values, and
vendor-prefixed spellings are not
read — an unread value states nothing
while the words beside it still show
with the value already carried, and
no shorthand is read as resetting it;
the value only governs the spacing
between CJK ideographs and
neighbouring Latin letters, digits,
or punctuation, so elsewhere — and in
a browser without support for the
property — it changes nothing shown),
and a stated CSS ``unicode-bidi``
(inline or stylesheet class under the
same cascade; how the passage takes
part in the bidirectional ordering of
mixed-direction text — only ``embed``,
``isolate``, ``bidi-override``,
``isolate-override``, or
``plaintext``, lowercase however the
book cased it, read — carried as
``unicode-bidi:<value>`` on the run,
links, table cells, and list items
included, shown as the one fixed
``unicode-bidi`` declaration it
names, no CSS text from the book
kept; carried inside the element
stating it until a nested element
states its own and restored after it,
though the property does not
inherit, a stated ``normal`` — the
initial value, a stated
``initial``/``unset`` stating the
same — riding unstated as the
explicit reset, while ``inherit``
states nothing and keeps the carried
enclosing value; a keyword beside
another, a keyword twice, ``revert``,
quoted and functional values, and
vendor-prefixed spellings are not
read — an unread value states nothing
while the words beside it still show
with the value already carried, and
no shorthand is read as resetting it;
the value only governs the
bidirectional ordering of
mixed-direction text, so in
single-direction text it changes
nothing shown, and the
``<bdi>``/``<bdo>`` elements are
still not read),
and a stated CSS ``image-rendering``
(inline or stylesheet class under the
same cascade; how the browser scales
the book's images when it shows them
larger or smaller than their own
size — only ``auto``, ``smooth``,
``high-quality``, ``crisp-edges``, or
``pixelated``, lowercase however the
book cased it, read — carried as
``image-rendering:<value>`` on the
run, links, table cells, and list
items included, and stamped on each
image inside the passage, the
image's own stated value winning,
shown as the one fixed
``image-rendering`` declaration it
names, on the run and on the image
the reader already renders, no CSS
text from the book kept; inherited
from a container around the prose
until a nested element states its
own and restored after it, a stated
``auto`` — the initial value, a
stated ``initial`` stating the same
— riding as stated as the explicit
reset, while ``inherit``/``unset``
state nothing and keep the enclosing
value, as the property inherits; a
keyword beside another, a keyword
twice, ``revert``, quoted and
functional values, and
vendor-prefixed spellings are not
read — an unread value states
nothing while the images beside it
still show with the value already
carried, and no shorthand is read as
resetting it; the value only governs
how the browser scales images the
reader already renders — no image is
invented or upscaled by the reader —
so at an image's own size, and in a
browser without support for the
property, it changes nothing shown),
and a stated CSS ``object-fit``
(inline or stylesheet class under the
same cascade; how the browser fits
the book's images into their box —
only ``fill``, ``contain``,
``cover``, ``none``, or
``scale-down``, lowercase however the
book cased it, read — carried as
``object-fit:<value>`` on the run,
links, table cells, and list items
included, and stamped on each image
inside the passage, the image's own
stated value winning, shown as the
one fixed ``object-fit`` declaration
it names, on the run and on the image
the reader already renders, no CSS
text from the book kept; carried from
a container around the prose until a
nested element states its own and
restored after it, a stated ``fill``
— the initial value, a stated
``initial`` stating the same —
riding as stated as the explicit
reset, while ``inherit``/``unset``
state nothing and keep the enclosing
value, though the property does not
inherit and the carried value rides
only inside the element stating it; a
keyword beside another, a keyword
twice, ``revert``, quoted and
functional values, and
vendor-prefixed spellings are not
read — an unread value states
nothing while the images beside it
still show with the value already
carried, and no shorthand is read as
resetting it; the value only governs
how the browser fits images the
reader already renders into their
box — no image is invented or
cropped by the reader — so where the
box follows the image's own size and
shape, and in a browser without
support for the property, it changes
nothing shown),
and a stated CSS ``object-position``
(inline or stylesheet class under the
same cascade; where inside its box the
browser places the book's images —
only the canonical form, one or two
tokens, each
``left``/``center``/``right``/``top``/``bottom``
or a percentage from ``0%`` to
``100%`` with bounded decimals,
lowercase however the book cased it, a
keyword pair written horizontal first
however the book ordered it, a single
token carried as stated, and a
percentage pair keeping its stated
order, read — carried as
``object-position:<value>`` on the
run, links, table cells, and list
items included, and stamped on each
image inside the passage, the image's
own stated value winning, shown as the
one fixed ``object-position``
declaration it names, on the run and
on the image the reader already
renders, no CSS text from the book
kept; carried from a container around
the prose until a nested element
states its own and restored after it,
a stated ``50% 50%`` — the initial
value, a stated ``initial`` stating
the same — riding as stated as the
explicit reset, while
``inherit``/``unset`` state nothing
and keep the enclosing value, though
the property does not inherit and the
carried value rides only inside the
element stating it; lengths, the
three- and four-token offset forms, a
keyword twice or beside its opposite
on the same axis, ``revert``, quoted
and functional values, and
vendor-prefixed spellings are not read
— an unread value states nothing while
the images beside it still show with
the value already carried, and no
shorthand is read as resetting it; the
value only governs where the browser
places images the reader already
renders inside their box — it matters
when ``object-fit`` crops or
letterboxes, and no image is invented
or cropped by the reader — so at an
image's natural size, where the box
follows the image's own size and
shape, and in a browser without
support for the property, it may
change nothing shown),
and a stated CSS ``aspect-ratio``
(inline or stylesheet class under the
same cascade; the shape the browser
gives the box of the book's images
and containers — only the canonical
form, ``auto``, a bounded ratio such
as ``4 / 3`` (each side a positive
number no more than 10000 with
bounded decimals, padding dropped, a
whole-number ratio reduced to its
simplest terms, and the quotient
itself between 1/100 and 100), or
``auto`` beside that ratio, written
``auto`` first however the book
ordered it, read — carried as
``aspect-ratio:<value>`` on the run,
links, table cells, and list items
included, and stamped on each image
inside the passage, the image's own
stated value winning, shown as the
one fixed ``aspect-ratio``
declaration it names, on the run and
on the image the reader already
renders, no CSS text from the book
kept; carried from a container
around the prose until a nested
element states its own and restored
after it, a stated ``auto`` — the
initial value, a stated ``initial``
stating the same — riding as stated
as the explicit reset, while
``inherit``/``unset`` state nothing
and keep the enclosing value, though
the property does not inherit and
the carried value rides only inside
the element stating it; a ratio
stated twice, ``auto`` twice or
beside anything but one ratio, a
zero, negative, or out-of-bounds
side or quotient, ``revert``,
quoted and functional values, and
vendor-prefixed spellings are not
read — an unread value states
nothing while the images beside it
still show with the value already
carried, and no shorthand is read as
resetting it; the value only governs
the shape of the box of images and
passages the reader already renders
— no image is invented or resized
by the reader, and the container box
itself is not recreated — so where
the box follows the image's own size
and shape, and in a browser without
support for the property, it may
change nothing shown),
and a stated CSS
``image-orientation`` (inline or
stylesheet class under the same
cascade; whether the browser
applies the EXIF orientation
metadata of the book's images when
it shows them — only one
allowlisted keyword, ``none`` or
``from-image``, lowercase however
the book cased it, read — carried
as ``image-orientation:<value>``
on the run, links, table cells,
and list items included, and
stamped on each image inside the
passage, the image's own stated
value winning, shown as the one
fixed ``image-orientation``
declaration it names, on the run
and on the image the reader
already renders, no CSS text from
the book kept; carried from a
container around the prose until a
nested element states its own and
restored after it, a stated
``from-image`` — the initial
value, a stated ``initial``
stating the same — riding as
stated as the explicit reset,
while ``inherit``/``unset`` state
nothing and keep the enclosing
value, though the property does
not inherit and the carried value
rides only inside the element
stating it; the deprecated angle
and flip forms, a keyword beside
another, a keyword twice,
``revert``, quoted and functional
values, and vendor-prefixed
spellings are not read — an unread
value states nothing while the
images beside it still show with
the value already carried, and no
shorthand is read as resetting it;
the value only governs whether the
browser applies EXIF orientation
to images the reader already
renders — no image is invented or
rotated by the reader — so an
image without EXIF orientation
metadata, and a browser without
support for the property, is
unaffected),
and a stated CSS ``box-sizing``
(inline or stylesheet class under
the same cascade; whether a stated
width or height covers the content
alone or the padding and border
too — the universal-selector reset
many books state for every box —
only one allowlisted keyword,
``content-box`` or ``border-box``,
lowercase however the book cased
it, read — carried as
``box-sizing:<value>`` on the run,
links, table cells, and list items
included, and stamped on each
image inside the passage, the
image's own stated value winning,
shown as the one fixed
``box-sizing`` declaration it
names, on the run and on the image
the reader already renders, no CSS
text from the book kept; carried
from a container around the prose
until a nested element states its
own and restored after it, a
stated ``content-box`` — the
initial value, a stated
``initial`` stating the same —
riding as stated as the explicit
reset, while ``inherit``/``unset``
state nothing and keep the
enclosing value, though the
property does not inherit and the
carried value rides only inside
the element stating it; a keyword
beside another, a keyword twice,
``revert``, quoted and functional
values, and vendor-prefixed
spellings are not read — an unread
value states nothing while the
images beside it still show with
the value already carried, and no
shorthand is read as resetting it;
the value only governs how a
stated width or height is counted
for boxes the reader already
renders with width, border, or
padding — no box, width, border,
or padding is invented by the
reader, and the container box
itself is not recreated — so where
a box states no width or height,
or has no padding or border to
count, and in a browser without
support for the property, it may
change nothing shown),
and a stated CSS
``text-size-adjust``
(inline or stylesheet class under
the same cascade; how much the
book asks a mobile browser to
inflate its text when it
autosizes it for a small screen —
the ``100%`` many books state so
their text is not inflated past
the size they set, or ``none`` to
forbid the inflation outright —
only ``none``, ``auto``, or one
canonical bounded percentage
from 0% to 1000%, a leading
``+``/zeros and trailing
fraction zeros stripped, read —
carried as
``text-size-adjust:<value>`` on
the run, links, table cells, and
list items included, shown as
the one fixed
``text-size-adjust`` declaration
it names, no CSS text from the
book kept; carried from a
container around the prose until
a nested element states its own
and restored after it, a stated
``auto`` — the initial value, a
stated ``initial`` stating the
same — riding as stated as the
explicit reset, while
``inherit``/``unset`` state
nothing and keep the enclosing
value, as the property inherits;
a negative or over-bound
percentage, a unit other than
``%``, a bare number, an
exponent form, a value beside
another, a value twice,
``revert``, quoted and
functional values, and
vendor-prefixed spellings are
not read — an unread value
states nothing while the words
beside it still show with the
value already carried, and no
shorthand is read as resetting
it; the value only governs
mobile text autosizing — no size
is invented by the reader, and
only the unprefixed declaration
is emitted — so on a desktop
browser, which may ignore the
property, and where no
autosizing happens, it changes
nothing shown),
and a stated CSS
``quotes``
(inline or stylesheet class under
the same cascade; the quotation
marks a ``<q>`` shows, outer pair
first, then the nested pairs —
the ``«`` ``»`` a Portuguese or
French book states, with ``“``
``”`` nested inside, or ``none``
for a book whose quotations carry
no marks — only ``none``,
``auto``, or one to four pairs of
quoted strings, each one or two
characters drawn only from a
fixed set of quotation
characters, read — carried as
``quotes:<value>`` on the run,
links, table cells, and list
items included, the marks in
canonical form joined by ``|``,
shown as the one fixed
``quotes`` declaration those
marks name, rebuilt from the
marks alone, no CSS text from the
book kept; carried from a
container around the prose until
a nested element states its own
and restored after it, a stated
``auto`` — the initial value, a
stated ``initial`` stating the
same — riding as stated as the
explicit reset, while
``inherit``/``unset`` state
nothing and keep the enclosing
value, as the property inherits;
a mark outside the fixed set, an
empty or longer string, an odd
count or a fifth pair, an
unquoted mark, a keyword beside
the marks, ``revert``,
functional values, escapes, and
vendor-prefixed spellings are
not read — an unread value
states nothing while the words
beside it still show with the
value already carried, and no
shorthand is read as resetting
it; the value only governs the
marks a ``<q>`` shows — marks
typed into the text itself are
the text, and no mark is
invented by the reader — so
where a passage holds no
``<q>``, it changes nothing
shown),
and a stated CSS
``forced-color-adjust``
(inline or stylesheet class under
the same cascade; whether the
browser may repaint a passage in
the reader's forced colours — the
high-contrast palette a reader
chooses — or the book asks to
keep its own colours there, as a
colour-coded legend does — only
``auto`` or ``none`` read,
lowercase however the book cased
it — carried as
``forced-color-adjust:<value>``
on the run, links, table cells,
and list items included, shown as
the one fixed
``forced-color-adjust``
declaration that keyword names, no
CSS text from the book kept;
carried from a container around
the prose until a nested element
states its own and restored after
it, a stated ``auto`` — the
initial value, a stated
``initial`` stating the same —
riding as stated as the explicit
reset, while ``inherit``/``unset``
state nothing and keep the
enclosing value, as the property
inherits; the newer
``preserve-parent-color``
keyword, a keyword beside another
or twice, ``revert``, quoted and
functional values, and
vendor-prefixed spellings are not
read — an unread value states
nothing while the words beside it
still show with the value already
carried, and no shorthand is read
as resetting it; the value only
governs repainting in a forced-
colours mode — no colour is
invented by the reader beyond
what the passage already states —
so where no forced-colours mode
is active, and in a browser
without support for the property,
it changes nothing shown),
and a stated CSS
``print-color-adjust``
(inline or stylesheet class under
the same cascade; whether the
browser may adjust a passage's
colors when printing or exporting
to PDF to save ink, or the book
asks for them exactly as stated
there, as a color-coded legend
does — only ``auto``,
``economy``, or ``exact`` read,
lowercase however the book cased
it — carried as
``print-color-adjust:<value>``
on the run, links, table cells,
and list items included, shown as
the one fixed
``print-color-adjust``
declaration that keyword names, no
CSS text from the book kept;
carried from a container around
the prose until a nested element
states its own and restored after
it, a stated ``auto`` — the
initial value, a stated
``initial``/``unset`` stating the
same, as the property does not
inherit — riding as stated as the
explicit reset, while ``inherit``
states nothing and keeps the
enclosing value; a keyword beside
another or twice, ``revert``,
quoted and functional values, and
vendor-prefixed spellings are not
read — an unread value states
nothing while the words beside it
still show with the value already
carried, and no shorthand is read
as resetting it; the value only
governs color adjustment when
printing or exporting to PDF — no
color is invented by the reader
beyond what the passage already
states, and the reader's own
print rules still force black
text on a transparent background,
which ``exact`` does not undo —
so on screen, and in a browser
without support for the property,
it changes nothing shown),
and a stated CSS ``accent-color``
(inline or stylesheet class under the
same cascade; the colour the book
states for the form controls inside a
passage — a checkbox, a radio button,
a progress bar in a workbook or a form
the book carries — only ``auto`` or
one allowlisted colour read, an
allowlisted named colour,
``currentcolor``, or a
``#rgb``/``#rrggbb`` hex value
re-emitted as lowercase ``#rrggbb``,
the same bounded subset the text and
decoration colours are read in,
lowercase however the book cased it —
carried as ``accent-color:<value>`` on
the run, links, table cells, and list
items included, shown as the one fixed
``accent-color`` declaration that
value names, no CSS text from the book
kept; carried from a container around
the prose until a nested element
states its own and restored after it,
a stated ``auto`` — the initial value,
a stated ``initial`` stating the same
— riding as stated as the explicit
reset, while ``inherit``/``unset``
state nothing and keep the enclosing
value, as the property inherits; a
colour beside another word or twice,
``transparent``, ``revert``, quoted
and functional values, alpha hex
forms, system colours, and
vendor-prefixed spellings are not read
— an unread value states nothing while
the words beside it still show with
the value already carried, and no
shorthand is read as resetting it; the
value only colours form controls and
progress bars rendered inside the
passage — no colour is invented by the
reader beyond what the book states,
and the reader's own controls outside
the passage are unaffected — so where
the passage holds no such control, and
in a browser without support for the
property, it changes nothing shown),
and a stated CSS ``color-scheme`` (inline
or stylesheet class under the same
cascade; which colour scheme the book
states a passage is designed for — a dark
panel, a light form, a passage supporting
both — only one allowlisted value read,
``normal``, ``light``, ``dark``, ``light
dark``, ``dark light``, ``only light``, or
``only dark``, lowercase however the book
cased it, the words joined by one space
however the book spaced them — carried as
``color-scheme:<value>`` on the run,
links, table cells, and list items
included, shown as the one fixed
``color-scheme`` declaration that value
names, no CSS text from the book kept;
carried from a container around the prose
until a nested element states its own and
restored after it, a stated ``normal`` —
the initial value, a stated ``initial``
stating the same — riding as stated as the
explicit reset, while
``inherit``/``unset`` state nothing and
keep the enclosing value, as the property
inherits; a custom scheme name, ``only``
alone or beside both schemes, a scheme
twice, ``normal`` beside another word,
``revert``, quoted and functional values,
and vendor-prefixed spellings are not read
— an unread value states nothing while the
words beside it still show with the value
already carried, and no shorthand is read
as resetting it; the value only tells the
browser which scheme to draw the
browser-drawn parts inside the passage in
— form controls and system colours — it
does not itself recolour the book's text
or background, no scheme is invented by
the reader beyond what the book states,
and the reader's own controls and theme
outside the passage are unaffected — so
where the passage holds no such part, and
in a browser without support for the
property, it changes nothing shown),
and a stated CSS ``caret-color``
(inline or stylesheet class under the
same cascade; the colour the book
states for the text cursor inside a
passage — the blinking insertion point
in a workbook answer field or a form
the book carries — only ``auto`` or
one allowlisted colour read, an
allowlisted named colour,
``currentcolor``, or a
``#rgb``/``#rrggbb`` hex value
re-emitted as lowercase ``#rrggbb``,
the same bounded subset the text and
decoration colours are read in,
lowercase however the book cased it —
carried as ``caret-color:<value>`` on
the run, links, table cells, and list
items included, shown as the one fixed
``caret-color`` declaration that
value names, no CSS text from the book
kept; carried from a container around
the prose until a nested element
states its own and restored after it,
a stated ``auto`` — the initial value,
a stated ``initial`` stating the same
— riding as stated as the explicit
reset, while ``inherit``/``unset``
state nothing and keep the enclosing
value, as the property inherits; a
colour beside another word or twice,
``transparent``, ``revert``, quoted
and functional values, alpha hex
forms, system colours, and
vendor-prefixed spellings are not read
— an unread value states nothing while
the words beside it still show with
the value already carried, and no
shorthand is read as resetting it; the
value only colours the text cursor in
editable fields rendered inside the
passage — no colour is invented by the
reader beyond what the book states,
and the reader's own fields outside
the passage are unaffected — so where
the passage holds no editable field,
and in a browser without support for
the property, it changes nothing
shown),
and
a stated CSS ``letter-spacing`` of a positive length
(``normal`` or a non-positive length switches it off over
inheritance; a unitless nonzero value is not read; shown at
one fixed spacing as ``spaced``, the stated length never
kept), and a stated CSS ``word-spacing`` of a positive
length the same way (shown at one fixed gap as
``word-spaced``, each spacing switching off without touching
the other), and a stated relative CSS ``font-size`` (inline or
stylesheet class under the same cascade; ``larger``/``large``
and up or an em/rem/percentage above the surrounding text
carried as ``large``, ``smaller``/``small`` and down or one
below it as ``small``, ``medium`` or a relative size at the
surrounding size stated, not absent, returning words to that
size over inheritance and over a ``<small>`` tag; shown at one
fixed step each way, the stated size never kept; absolute
lengths — a size against a base this reader does not share —
unitless/negative/zero values, and the ``font`` shorthand are
not read), and a stated CSS ``font-family`` (inline or
stylesheet class under the same cascade; carried as ``mono``
when the first generic family in the list is
``monospace``/``ui-monospace``, a stated family whose first
generic is another kind — or ``initial`` — stated, not
absent, switching monospace off over inheritance and over a
``<code>``/``<kbd>``/``<samp>`` tag; shown at the reader's
own monospace, only the generic word read and no named font
kept; a named family alone, a quoted ``"monospace"``, and
the ``font`` shorthand are not read), and a stated CSS
``float`` of ``left``/``right`` (inline or stylesheet class
under the same cascade; the drop cap, the pull quote or
sidebar set beside the prose; carried as
``float-left``/``float-right``, ``none`` stated, not absent,
returning words an enclosing element floated to the flow
and a stated side replacing an enclosing one; shown at one
fixed width, only the side kept and the stated width/margins
never kept; the logical ``inline-start``/``inline-end``
values and a float inside a table are not read), a stated
CSS ``clear`` of ``left``/``right``/``both`` (inline or
stylesheet class under the same cascade; the heading after
a pull quote, the section after a floated sidebar, the
empty ``.clear`` spacer between them; carried as the
allowlisted side word on the block, ``none`` stated, not
absent, stating no clearing on that element; clear does
not inherit and the reader has no container box, so a
container's clear is carried to its first text block and
consumed there and an empty spacer's to the next text
block, no empty paragraph standing in the text; the
logical ``inline-start``/``inline-end`` values and a clear
inside a table are not read, and a clear with no text
block after it in the chapter states nothing), a stated
CSS ``break-before``/``break-after`` of ``page`` (inline
or stylesheet class under the same cascade; the part
title a book starts on a fresh page, the section after a
part's end; the legacy ``page-break-before``/
``page-break-after`` of ``always`` read as aliases of the
same property, in declaration order; carried as one bit
on the first text block after the break, shown as a real
page break where the reader is paged or printed and one
fixed gap in the continuous column; ``auto``/``avoid``/
``none`` stated, not absent, stating no forced break on
that element; the page-side ``left``/``right``/``recto``/
``verso`` values map to the same bit, which side of a
spread not kept; the column/region values are not
read; a container's
``break-before`` is carried to its first text block and
consumed there and an empty spacer's to the next text
block, a ``break-after`` to the first text block after
the element stating it, no empty paragraph standing in
the text; a break before the chapter's first block or
with no text block after it states nothing, consecutive
stated breaks are one break, and a break inside a table
or on an inline element is not read), a stated CSS
``break-inside`` of ``avoid``/``avoid-page``/
``avoid-column`` (inline or stylesheet class under the
same cascade; the stanza, figure, quotation, row
group, or cell a book asks not to split across pages
or columns; the legacy ``page-break-inside`` of
``avoid`` read as an alias of the same property, in
declaration order; carried as the allowlisted word on
the block, row, cell, or figure/section group, shown
as the one fixed declaration it names where the reader
is paged or printed; ``auto`` stated, not absent,
resetting a stylesheet value on the same element;
``avoid-region`` and a value on an inline element, on
a block inside a cell, or on the chapter's html/body
are not read; break-inside does not inherit and the
reader has no container box, so a container's value is
carried to each block inside it and each block is kept
whole, though a break between two blocks of a
multi-block container can still fall there), a stated
CSS ``orphans``/``widows`` count (inline or stylesheet
class under the same cascade, each property cascading
on its own; the fewest lines of a paragraph a book
asks to leave at a page's or column's foot or carry to
its head; carried as one allowlisted count from 1 to
10 on the block, row, cell, or figure/section group,
shown as the one fixed declaration it names where the
reader is paged or printed; both properties inherit,
so a container's or the chapter's html/body count
holds for the blocks inside it until a nearer element
states its own; the initial value 2 stamps nothing, so
a stated ``2``/``initial`` resets an inherited count
to the reader's own default and ``inherit``/``unset``
keep the inherited one; zero, a negative, fractional,
huge, or non-integer count states nothing, and a value
on an inline element or on a block inside a cell is
not read), a stated
CSS ``text-align-last`` (inline or stylesheet class
under the same cascade as ``text-align``; the last
line of a justified paragraph centred, or a signature
block's last line set at the end; carried as one
allowlisted word on the block, row, cell, or
figure/section group, shown as the one fixed
declaration it names; it inherits, so a container's
or the chapter's html/body value holds for the blocks
inside it until a nearer element states its own; the
initial ``auto`` stamps nothing, so a stated
``auto``/``initial`` resets an inherited value to the
reader's own last line and ``inherit``/``unset`` keep
the inherited one; ``match-parent``, unknown,
expression, and vendor-prefixed values state nothing,
and a value on an inline element or on a block inside
a cell is not read), a stated
CSS ``width``/``max-width``/``min-width`` (inline or stylesheet
class under the same cascade, each property cascading
on its own; the narrow measure a book sets a poem,
letter, or sidebar to, the least width a stanza asks
for, or the whole chapter's measure stated on the
html/body; carried as one bounded canonical length on
the block — lengths in em/rem/px/pt/pc/in/cm/mm/q/ex/ch
converted approximately to em and clamped, a width or
maximum to 8–60em or 15–100% of the reader's column, a
minimum to 0–32em or 0–100%, written with at most two
decimal places — and shown as that one declaration, a
width or minimum
further capped at the column it sits in
(``min(<value>,100%)``) so it cannot force horizontal
overflow; none of them inherits and the reader has
no container box, so a container's measure is
stamped on each text block inside it, combined with
the block's own — the narrower width, the tighter
maximum, the larger
minimum, percentages reckoned nominally against a
46em column and not compounded through nesting — a
stated ``none``/``auto``/``initial``/``unset``/zero
winning its own cascade but not widening a block past
a constrained container, and ``inherit`` taking the
enclosing constraint; negative, unitless nonzero,
viewport-unit, intrinsic-keyword, and functional
values state nothing; the logical
``inline-size``/``max-inline-size``/``min-inline-size``
spellings are read as this same width family in
horizontal writing and as the height family in
vertical writing (the element's own stated
``writing-mode``, else the inherited one), cascading
with the physical name in declaration order — inline
and stylesheet alike, specificity and ``!important``
deciding across the names — and bounded by the family
they name on that element, a stylesheet rule keeping
the value under the union of both families' bounds
until an element's writing mode says which family it
names; and a value on an inline
 element, an image,
a scene break, or inside a table — the table, a row,
a cell, or the caption's own — is not read), a stated
CSS ``height``/``max-height``/``min-height`` (inline or
stylesheet class under the same cascade, each property
cascading on its own; the exact height a book sets a
sidebar or title block to, the most height a boxed
panel asks for, the least height a panel asks for, or
the whole chapter's constraint stated on the html/body;
carried as one bounded canonical length on the block —
lengths in em/rem/px/pt/pc/in/cm/mm/q/ex/ch converted
approximately to em and clamped, an exact height to
2–40em or 10–100%, a maximum to 6–80em or 15–100%, a
minimum to 0–24em or 0–100%, written with at most two
decimal places — and shown capped against the viewport:
a stated exact height as a ``min-height`` floor the
block may grow past, so its words are never clipped or
spilled over what follows, beside a stated minimum the
larger floor standing, either floor further capped at
60% of the viewport height so it cannot force a
screenful of blank space, a stated maximum further
capped at 80% of the viewport height and shown with
``overflow:auto`` so words past it scroll inside the
panel; none of them inherits and the reader has no
container box, so a container's constraint is stamped
on each text block inside it, combined with the
block's own — the narrower height, the tighter
maximum, the larger minimum, percentages reckoned
nominally against a 40em container height and not
compounded through nesting — a stated
``none``/``auto``/``initial``/``unset``/zero winning
its own cascade but not freeing a block from a
constrained container, and ``inherit`` taking the
enclosing constraint; negative, unitless nonzero,
viewport-unit, intrinsic-keyword, and functional
values state nothing; the logical ``block-size``/
``max-block-size``/``min-block-size`` spellings are
read as this same height family in horizontal writing
and as the width family in vertical writing, the same
way; and a value on an inline element, an image,
a scene break, or inside a table — the table, a row, a
cell, or the caption's own — is not read), a stated
CSS multi-column layout (``column-count`` of 2, 3, or 4
— a stated 5-12 clamped to 4 — ``column-width``
converted approximately to em and bucketed to a few
fixed steps, and the ``columns`` shorthand stating
both, inline or stylesheet class under the same
cascade, each longhand cascading on its own and the
shorthand resetting the longhand it omits, with a
stated ``column-rule`` between the columns (or its
width/style/color longhands under the same cascade,
the shorthand resetting the ones it omits to
medium/none/currentcolor) kept as a style at a
bucketed ``thin``/``medium``/``thick`` width — a stated
length converted approximately and bucketed, the
stated color never kept, only whether it would show;
``none``/``hidden``, a zero width, or a transparent
color shows no rule, and a rule stated without
columns on the same element shows nothing and does
not undo an enclosing container's, with a stated
``column-gap`` (or the column component of the
``gap`` shorthand) on the element stating the
columns converted approximately to em, bucketed to
a few fixed steps, and clamped — ``normal`` the
one-em step, a stated percentage reckoned against a
nominal forty-em container, the stated length never
kept, a gap stated without columns showing nothing
and not undoing an enclosing container's — and a
stated ``column-span: all`` kept as the kind
``span`` on the block, on each block a spanning
container holds, or on the figure/section group
itself, so it reads at the full width between the
column boxes it interrupts, a stated ``none``
resetting a stylesheet ``all`` on the same element
and an element stating its own columns and ``all``
carrying its own kind, and a stated ``column-fill``
on the element stating the columns kept only as
``auto``/``balance-all`` riding in the kind after any
gap — the initial ``balance`` unstated but resetting
a stylesheet ``auto`` on the same element, a fill
stated without columns showing nothing and not
undoing an enclosing container's; reduced to
one allowlisted kind on each block, image, group, or
cell, no CSS text from the book kept, the reader
drawing a kept rule in its own text color; consecutive
blocks of one kind shown inside one fixed multi-column
box at the stated gap step (the reader's two-em
default when none is stated) and the stated width
step — or
a fixed least width for a count alone — as the least
width a column may take, so a narrow screen gives way
to fewer, wider columns; column properties do not
inherit, they apply to the block container, so a
container's kind is stamped on each block it holds,
the innermost stated container winning and a nested
``1``/``auto`` not undoing an enclosing container's
columns, a figure's or section's own kind stamped on
its blocks and a container around it stamping the
group, a cell's own kind shown on the cell; a stated
``1``/``auto`` stated, not absent, resetting a
stylesheet value on the same element; huge, negative,
fractional, percentage, expression, url, and
vendor-prefixed values, a value on an inline element,
a row or row group, a block inside a cell, or the
chapter's html/body are not read, and neither is a
span stated on a cell), a stated
CSS ``font-stretch`` (inline or stylesheet class under the
same cascade; a condensed keyword or a percentage below
normal width carried as ``condensed``, an expanded
keyword or a percentage above it as ``expanded``, shown
at one fixed step each way, the stated keyword step or
percentage never kept; ``normal`` or a percentage at
normal width stated, not absent, returning words an
enclosing element set condensed or expanded to the
normal width; unitless and zero values are not read),
a stated CSS ``overflow-wrap``/``word-break`` (inline or
stylesheet class under the same cascade;
``break-word``/``anywhere`` carried as
``overflow-wrap-break-word``/``overflow-wrap-anywhere`` and
``break-all``/``keep-all`` as
``word-break-all``/``word-break-keep-all``, shown as the one
fixed declaration each names, no CSS text from the book
kept; the legacy ``word-wrap`` name is the same property as
``overflow-wrap`` and is read as it in declaration order,
and the deprecated ``word-break: break-word`` is read as the
pair a browser computes for it — ``word-break: normal`` with
``overflow-wrap: anywhere`` — at its place in declaration
order; the initial ``normal`` of either property stated, not
absent, returning words an enclosing element set to break or
never break to the usual breaking, as both properties
inherit from a container around the prose; unknown and
vendor-prefixed values are not read, and the reader's own
prose states no breaking of its own (only ``pre`` breaks
long words in its base style), so an unstated passage keeps
the usual breaking),
a stated CSS ``hyphens`` (inline or stylesheet class
under the same cascade; ``auto`` carried as
``hyphens-auto`` and ``none`` as ``hyphens-none``, shown
as the one fixed declaration each names, no CSS text
from the book kept; ``manual`` stated, not absent,
returning words an enclosing element set to hyphenate
or never break to the default, as ``hyphens`` inherits
from a container around the prose; unknown and
vendor-prefixed values are not read, and ``auto``
hyphenates only where the browser knows the words'
language — the read page states the work's catalog
language on the article when every record's claim is
the same short well-formed tag, normalized; free-text,
hostile, or disagreeing claims state nothing, and the
reader's own chrome stays ``en``; and a language the
book itself states with ``lang``/``xml:lang`` — on the
chapter's html/body, a container, a block or heading, a
table/row/cell, or a foreign passage inside one — is
kept per block and per run as one short normalized tag
(``lang:<tag>`` on the run, links and ruby included),
inherited until a nested element states its own and
restored after it, the reader emitting it as a ``lang``
attribute on the block, cell, or run and re-validating
the tag before emitting; free-text, hostile, or
overlong claims state nothing, no attribute text from
the book is kept, and the tag is the book's claim,
never verified against the words), a stated CSS
``writing-mode`` (inline or stylesheet class under
the same cascade; ``vertical-rl`` carried as
``writing-vertical-rl``, ``vertical-lr`` as
``writing-vertical-lr``, and ``horizontal-tb`` as
``writing-horizontal-tb`` on the run, links and
table cells included, and the one mode every run
of a block or cell states on the block/cell itself,
shown as the one fixed declaration each mode names
— a vertical showing also bounded by one fixed
``max-height`` with sideways scrolling, so a long
vertical block wraps into columns inside the
reader's column instead of one strip taller than
the screen — no CSS text from the book kept;
inherited from the chapter's html/body or a
container until a nested element states its own
and restored after it, ``horizontal-tb`` stated,
not absent, returning words an enclosing vertical
element set upright to horizontal lines;
``sideways-rl``/``sideways-lr``, unknown, and
vendor-prefixed values are not read), a stated CSS
``text-orientation`` (inline or stylesheet class
under the same cascade; ``upright`` carried as
``orientation-upright``, ``mixed`` as
``orientation-mixed``, and ``sideways`` as
``orientation-sideways`` on the run, links and table
cells included, and the one orientation every run of
a block or cell states on the block/cell itself,
shown as the one fixed declaration each value names
— no CSS text from the book kept; inherited from
the chapter's html/body or a container until a
nested element states its own and restored after it,
``mixed`` stated, not absent, returning words an
enclosing element set upright or sideways to the
usual mixed setting; ``sideways-right`` is read as
``sideways``; ``sideways-left``, unknown, and
vendor-prefixed values are not read), a stated CSS
``text-combine-upright`` (inline or stylesheet class
under the same cascade; ``all`` carried as
``combine-all``, ``none`` as ``combine-none``, and
``digits 2``/``digits 3``/``digits 4`` as
``combine-digits-2``/``combine-digits-3``/
``combine-digits-4`` on the run, links and table
cells included, and the one combine every run of a
block or cell states on the block/cell itself, shown
as the one fixed declaration each value names — no
CSS text from the book kept; carried from the
chapter's html/body or a container until a nested
element states its own and restored after it, so it
reaches a vertical passage nested inside, ``none``
stated, not absent, returning words an enclosing
element combined to the column's usual setting;
``digits`` with a count outside 2-4 or no count,
unknown values, and the vendor-prefixed
``-webkit-text-combine``/``-epub-text-combine``
spellings are not read),
and a stated CSS ``line-height`` (inline or
stylesheet class under the same cascade; inherited from the
html/body or a container, a stated ``normal`` or an ordinary
leading switching a tight/loose leading off; carried as
``tight`` for a stated leading at or below 1.3 times the font
size or ``loose`` at or above 1.8 — unitless, percentage, and
em/rem values alike — on the block, the reader showing one
fixed leading per allowlisted word and never keeping the
stated value; absolute lengths, zero/negative values, and the
``font`` shorthand are not read), and a stated block inset
(a quotation, letter, or verse stanza set in from the margin
by class; a stated positive ``margin``/``padding`` on the
inline sides — the ``margin-left``/``margin-right``/
``margin-inline-start``/``margin-inline-end`` and padding
longhands, and the ``margin``/``padding``/``margin-inline``/
``padding-inline`` shorthands expanded in declaration order
so a longhand after a shorthand wins its side and a
shorthand after a longhand resets it — inline or stylesheet
class under the same cascade, each longhand cascading on
its own, margin and padding adding rather than overriding,
the logical sides resolved to the physical side against the
block's stated direction; carried as ``left``/``right``/
``both`` on the block, the reader showing one fixed inset
per side and never keeping the stated length; an inset does
not inherit, but a container's margin shifts everything
inside it, so the block carries the union of its
containers' and its own insets and a stated zero inside an
inset container does not pull it back to the margin; a
stated zero or negative margin is stated, not absent, and
overrides a stylesheet inset under the cascade, while
``auto``, ``calc()``, a unitless nonzero value, a negative
padding, a shorthand with an invalid component, and an
inset stated on an inline element, a table, or a table
cell state nothing), and a stated vertical spacing (the
``margin-top``/``margin-bottom`` and ``padding-top``/
``padding-bottom`` longhands, the logical
``margin-block-start``/``margin-block-end`` and
``padding-block-start``/``padding-block-end`` spellings
read as the top/bottom they name in horizontal writing
and mapped onto those sides at expansion so the two
spellings of one side cascade together in declaration
order, and the ``margin``/``padding`` and
``margin-block``/``padding-block`` shorthands expanded
in declaration order beside the inline sides — inline
or stylesheet class under the same cascade, each side
cascading on its own; carried as one bounded canonical
length per side, a margin clamped to 0–6em or 0–20%
and a padding to 0–4em or 0–15%, the reader
re-validating each with the shared normalizers before
emitting it and never keeping the book's CSS text;
none of them inherits, a container's top spacing
stamping the first text block inside it and its bottom
spacing the last, combined with that block's own — the
larger margin, as adjoining margins collapse, padding
summed and capped — and the html/body spacing landing
only before the first and after the last block; a
stated zero, ``auto``, ``initial``, or ``unset`` resets
its side to the reader's own spacing while winning its
cascade, ``inherit`` takes the enclosing container's
spacing where that is stamped, a negative margin
states no pull-up and resets the same way, and a
negative or ``auto`` padding, ``calc()``/``var()``/
``url()``, a viewport unit, a unitless nonzero value, a
shorthand with an invalid component, and a value on an
inline element, an image, a scene break, or inside a
table state nothing), and a stated block
shading (a sidebar, pull quote, or warning box set apart by
a wash of color by class; a stated ``background-color`` or
a color/gradient in the ``background`` shorthand, the
shorthand resetting the color in declaration order so a
longhand after it wins and a shorthand after a longhand
resets it — inline or stylesheet class under the same
cascade; carried as one bit on the block, the reader
showing one fixed shading and never keeping the stated
color; a transparent, near-white, or almost-no-alpha wash
is stated, not absent, and overrides a stylesheet shading;
shading does not inherit, but a container's background
shows behind everything inside it, so the block carries the
union of its containers' and its own shading and a stated
transparent inside a shaded container does not unshade it;
the html/body page color, an image-only background,
``background-image`` alone, ``var()``, an unrecognized
color word, and a wash stated on an inline element, a
table, or a table cell state nothing), and a stated block
border (a sidebar, warning box, or pull quote set apart by
a rule by class, or a quotation ruled down one side; a
stated ``border`` or its side/component longhands, inline
or stylesheet class under the same cascade, components
tracked per side in declaration order so a longhand after
a shorthand wins its side and a shorthand after a longhand
resets it; carried as one bit on the block, the reader
showing one fixed border and never keeping the stated
width, style, color, or side; a stated ``none``/``hidden``
style, zero width, or transparent color is stated, not
absent, and overrides a stylesheet border; a border does
not inherit, but a container's box encloses everything
inside it, so the block carries its containers' border,
shown around each block, and a stated ``border: none``
inside a bordered container does not remove the
container's rule; the html/body page frame, images,
``var()``, an unrecognized token, and a border stated on
an inline element, a table, or a table cell state
nothing), a stated corner radius (``border-radius``,
its four physical corner longhands, and its four
logical corner longhands (``border-start-start-radius``
and kin, kept under their own names in a stylesheet
rule and resolved at the element to the physical corner
its writing mode and direction give it — start-start
the top-left in horizontal left-to-right text, the
top-right right-to-left or in ``vertical-rl``, the
top-left again in ``vertical-lr``, the stated pair
itself never turned — cascading against that corner's
physical name and the shorthand as one property), read
inline and from stylesheets under the same cascade as
the border, each
corner reduced to one bounded canonical length or
percentage per axis — clamped to 0–3em or 0–50%, other
units converted as the sibling lengths are — the
shorthand's one-to-four values expanded to the corners
and the slash form's or a longhand's second value
stating an elliptical corner's vertical axis, corners
cascading on their own in declaration order; radius
does not inherit, so a container's radius is stamped on
each text block inside it, as its border is, combined
with the block's own by the rounder corner on each
axis, a stated zero/``initial``/``unset`` resetting
square while winning its cascade and ``inherit``
taking the enclosing container's stamped radius,
neither undoing a rounded container; a negative,
unitless nonzero, functional, or viewport-unit value,
a shorthand with an invalid component, and a radius
stated on the html/body page frame, an inline element,
a table, or a table cell state nothing; the reader
re-validates the canonical value before emitting it,
and on a block with no border or shading it rounds
nothing visible), a stated box shadow
(``box-shadow``, read inline and from stylesheets
under the same cascade as the border, one to three
shadows each reduced to bounded canonical lengths
in em — offsets clamped to ±2em, blur to 0–2em,
spread to ±1em, other units converted as the
sibling lengths are — with an optional ``inset``
and an optional bounded colour (a named colour,
``currentcolor``, ``transparent``, or ``#rrggbb``,
stated at either end and re-emitted last); shadow
does not inherit, so a container's shadow is
stamped on each text block inside it, as its
border is, the nearest stated shadow winning whole
over a container's, a stated
``none``/``initial``/``unset`` or all-zero shadow
resetting it away while winning its cascade and
``inherit`` taking the enclosing container's
stamped shadow, neither undoing a shadowed
container; a negative blur, a unitless nonzero
length, a percentage, a functional or
viewport-unit value, a fourth shadow, one invalid
component, and a shadow stated on the html/body
page frame, an inline element, a table, or a table
cell state nothing; the reader re-validates the
canonical value before emitting it, and on a block
with no border or shading it shadows the block's
own box), a stated outline
(``outline`` and its ``outline-width``/
``outline-style``/``outline-color`` longhands, with
``outline-offset`` beside them, read inline and from
stylesheets under the same cascade as the border,
each component cascading on its own in declaration
order — the shorthand resetting the components it
omits to ``medium``/``none``/the unstated colour and
naming no offset — and reduced to a bounded
canonical form: a ``thin``/``medium``/``thick`` width
or a length clamped to 0–0.5em, an allowlisted
style, a bounded colour (a named colour,
``currentcolor``, ``transparent``, or ``#rrggbb``),
and an offset clamped to ±1em; outline does not
inherit, so a container's outline is stamped on each
text block inside it, as its border is, the nearest
stated visible outline winning whole with its
offset over a container's, a ``none`` style, a zero
width, or a stated ``initial``/``unset`` resetting
it away while winning its cascade and ``inherit``
taking the enclosing container's stamped outline,
neither undoing an outlined container; a negative
or unitless nonzero width, a percentage, a
functional or viewport-unit value, an
``auto``/``invert`` style or colour, one invalid
component, and an outline stated on the html/body
page frame, an inline element, a table, or a table
cell state nothing; the reader re-validates the
canonical outline and offset before emitting them,
and on a block with no border or shading the ring
stands around the block's own box), a stated text
shadow (``text-shadow``, read inline and from
stylesheets under the same cascade as the box
shadow, one to three shadows each reduced to
bounded canonical lengths in em — offsets clamped
to ±2em, blur to 0–2em, other units converted as
the sibling lengths are, no spread and no
``inset``, either invalidating the whole
declaration as in CSS — with an optional bounded
colour (a named colour, ``currentcolor``,
``transparent``, or ``#rrggbb``, stated at either
end and re-emitted last); in a browser the
property inherits and applies to inline text too,
but this reader carries it at block level as it
carries the box shadow, so a container's shadow is
stamped on each text block inside it — how the
inheritance reaches the words here — the nearest
stated shadow winning whole over a container's, a
stated ``none``/``initial``/``unset`` or all-zero
shadow resetting it away while winning its cascade
and ``inherit`` taking the enclosing container's
stamped shadow, neither undoing a shadowed
container, and a shadow stated on an inline
element alone not read; a negative blur, a
unitless nonzero length, a percentage, a
functional or viewport-unit value, a fourth
shadow, one invalid component, and a shadow stated
on the html/body page frame, an inline element, a
table, or a table cell state nothing; the reader
re-validates the canonical value before emitting
it, and the print stylesheet's reset still wins
over the emitted declaration), a stated filter
(``filter``, read inline and from stylesheets
under the same cascade as the shadows, one to
three functions each reduced to a bounded
canonical form — ``blur`` clamped to 0–0.5em,
other units converted as the sibling lengths are,
``brightness``/``contrast``/``saturate`` clamped
to 0–2, ``grayscale``/``sepia``/``invert``/
``opacity`` to 0–1, and ``hue-rotate`` to
±360deg, a percentage re-emitted as the number it
means; ``drop-shadow()``, ``url()``, and any other
function invalidate the whole declaration, as one
invalid component does in CSS); in a browser the
property does not inherit and applies to inline
elements and images too, but this reader carries
it at block level as it carries the shadows, so a
container's filter is stamped on each text block
inside it, the nearest stated filter winning
whole over a container's, a stated
``none``/``initial``/``unset`` or all-identity
filter resetting it away while winning its
cascade and ``inherit`` taking the enclosing
container's stamped filter, neither undoing a
filtered container, and a filter stated on an
inline element or an image alone not read; a
negative amount where CSS forbids one, a unitless
blur, a functional or viewport-unit argument, a
fourth function, one invalid component, and a
filter stated on the html/body page frame, an
inline element, an image, a table, or a table
cell state nothing; the reader re-validates the
canonical value before emitting it, and the print
stylesheet's reset still wins over the emitted
declaration), a stated transform
(``transform``, read inline and from stylesheets
under the same cascade as the filter, one to three
flat functions each reduced to a bounded canonical
form — ``rotate`` clamped to ±45deg, ``scale``
clamped to 0.5–2 with a stated equal pair
re-emitted as the one factor it means, and
``translate`` clamped to ±2em in em-converted
lengths; ``matrix()``, ``skew()``,
``perspective()``, the three-dimensional
functions, ``url()``, ``var()``, ``calc()``, and
any other function invalidate the whole
declaration, as one invalid component does in
CSS); in a browser the property does not inherit
and applies to inline elements and images too, but
this reader carries it at block level as it
carries the filter, so a container's transform is
stamped on each text block inside it, the nearest
stated transform winning whole over a container's,
a stated ``none``/``initial``/``unset`` or
all-identity transform resetting it away while
winning its cascade and ``inherit`` taking the
enclosing container's stamped transform, neither
undoing a transformed container, and a transform
stated on an inline element or an image alone not
read; a non-degree angle, a percentage scale or
length, a unitless nonzero length, a functional or
viewport-unit argument, a fourth function, one
invalid component, and a transform stated on the
html/body page frame, an inline element, an image,
a table, or a table cell state nothing; the reader
re-validates the canonical value before emitting
it, and the print stylesheet's reset still wins
over the emitted declaration), a stated blend mode
(``mix-blend-mode``, read inline and from stylesheets under the same cascade as the transform,
reduced to one canonical keyword from the fifteen blending
keywords — ``multiply``, ``screen``, ``overlay``,
``darken``, ``lighten``, ``color-dodge``, ``color-burn``,
``hard-light``, ``soft-light``, ``difference``,
``exclusion``, ``hue``, ``saturation``, ``color``, and
``luminosity``); in a browser the property does not
inherit and applies to inline elements and images too, but
this reader carries it at block level as it carries the
transform, so a container's blend mode is stamped on each
text block inside it, the nearest stated blend mode
winning whole over a container's, a stated
``normal``/``initial``/``unset`` resetting it away while
winning its cascade and ``inherit`` taking the enclosing
container's stamped blend mode, neither undoing a blended
container, and a blend mode stated on an inline element or
an image alone not read; ``none`` is not a value of this
property, so it states nothing and takes no part in the
cascade, and the newer compositing keywords, ``url()``,
``var()``, ``calc()``, any other value, and a blend mode
stated on the html/body page frame, an inline element, an
image, a table, or a table cell state nothing either; the
blend is against whatever the reader shows beneath the
block, so a book's backdrop is not reproduced exactly; the
reader re-validates the canonical keyword before emitting
it, and the print stylesheet's reset still wins over the
emitted declaration), a stated background blend mode
(``background-blend-mode``, read inline and from stylesheets under the same cascade as the blend mode,
reduced to one canonical comma-separated list of one to
three keywords — the fifteen blending keywords, with
``normal`` allowed per layer beside blended ones); in a
browser the property does not inherit and applies to inline
elements and images too, but this reader carries it at
block level as it carries the blend mode, so a container's
background blend mode is stamped on each text block inside
it, the nearest stated list winning whole over a
container's, a stated all-``normal`` list/``initial``/
``unset`` resetting it away while winning its cascade and
``inherit`` taking the enclosing container's stamped
background blend mode, neither undoing a blended container,
and a background blend mode stated on an inline element or
an image alone not read; ``none`` is not a value of this
property, so it states nothing and takes no part in the
cascade, and the newer compositing keywords, ``url()``,
``var()``, ``calc()``, an empty layer, a fourth layer, any
other value, and a background blend mode stated on the
html/body page frame, an inline element, an image, a table,
or a table cell state nothing either, one invalid layer
invalidating the whole declaration; the blend only shows
where the book also states layered backgrounds the reader
carries; the reader re-validates the canonical list before
emitting it, and the print stylesheet's reset still wins
over the emitted declaration), a stated isolation
(``isolation``, read inline and from stylesheets under the
same cascade as the blend modes, reduced to the one
canonical keyword ``isolate``, the only visible stated
value); in a browser the property does not inherit and
applies to inline elements and images too, but this reader
carries it at block level as it carries the blend modes, so
a container's isolation is stamped on each text block
inside it, the nearest stated isolation winning whole over
a container's, a stated ``auto``/``initial``/``unset``
resetting it away while winning its cascade and
``inherit`` taking the enclosing container's stamped
isolation, neither undoing an isolated container, and an
isolation stated on an inline element or an image alone
not read; ``none`` is not a value of this property, so it
states nothing and takes no part in the cascade, and
``url()``, ``var()``, ``calc()``, any other value, and an
isolation stated on the html/body page frame, an inline
element, an image, a table, or a table cell state nothing
either; the group only shows where descendants blend or
stack against each other, so an isolation on a plain block
changes nothing visible; the reader re-validates the
canonical keyword before emitting it, and the print
stylesheet's reset still wins over the emitted
declaration), a stated overflow
(``overflow`` and its ``overflow-x``/``overflow-y``
longhands, read inline and from stylesheets under the
same cascade as the isolation as one property family —
the shorthand stating both axes, a longhand its one
axis, the other keeping its initial ``visible`` where
nothing states it, declaration order within a block,
specificity and source order across rules, and
``!important`` deciding each axis under either name, so
a later longhand overrides the shorthand's axis beside
it and a later shorthand overrides both axes — reduced
to one canonical keyword, or two — the horizontal and
vertical keywords, each
``visible``/``hidden``/``clip``/``scroll``/``auto``, two
equal keywords riding as the one they name); in a
browser the property does not inherit and applies to
inline elements and images too, but this reader carries
it at block level as it carries the isolation, so a
container's overflow is stamped on each text block
inside it, the nearest stated overflow winning whole over
a container's, a stated all-``visible``/``initial``/
``unset`` resetting it away while winning its cascade, a
longhand reset winning its axis beside the other axis's
keyword, and ``inherit`` taking the enclosing
container's stamped overflow, a longhand ``inherit``
only its axis of it, neither undoing an overflowed
container, and an overflow stated on an inline element
or an image alone not read; ``none`` is not a value of
this property, so it states nothing and takes no part in
the cascade, and ``url()``, ``var()``, ``calc()``, more
than two keywords in the shorthand, more than one in a
longhand, any other value, and an overflow stated on the
html/body page frame, an inline element, an image, a
table, or a table cell state nothing either; a stated
``hidden`` or ``clip`` can hide text visually where the
box bounds it, but the words stay in the page and in
search, as with the opacity and visibility already
carried, and the overflow only shows where the contents
exceed the box the reader gives the block, so an overflow
on a plain block may change nothing visible; a stated
``visible`` axis beside a stated other axis rides as
stated, the browser's computed-value adjustment of such
a pair not modeled in the carried value; the reader
re-validates the canonical keywords before emitting
them, and the print
stylesheet's reset still wins over the emitted
declaration), a stated scroll behaviour
(``scroll-behavior``, read inline and from stylesheets
under the same cascade as the isolation, reduced to the
one canonical keyword ``smooth``, the only stated value
that changes anything); in a browser the property does
not inherit and applies to inline elements and images
too, but this reader carries it at block level as it
carries the isolation, so a container's scroll
behaviour is stamped on each text block inside it, the
nearest stated scroll behaviour winning whole over a
container's, a stated ``auto``/``initial``/``unset``
resetting it away while winning its cascade and
``inherit`` taking the enclosing container's stamped
scroll behaviour, neither undoing a gliding container,
and a scroll behaviour stated on an inline element or
an image alone not read; ``none`` is not a value of
this property, so it states nothing and takes no part
in the cascade, and ``url()``, ``var()``, ``calc()``,
any other value, and a scroll behaviour stated on the
html/body page frame, an inline element, an image, a
table, or a table cell state nothing either; the glide
only shows where the block is a scroll container — a
stated ``overflow: scroll`` or ``auto`` whose contents
exceed the box the reader gives it — so a scroll
behaviour on a plain block changes nothing visible,
and a reader's reduced-motion preference is the
browser's and the user's setting, not modeled or
overridden; the reader re-validates the canonical
keyword before emitting it, and the print stylesheet's
reset still wins over the emitted declaration), a stated
overscroll behaviour (``overscroll-behavior`` and its
``overscroll-behavior-x``/``overscroll-behavior-y``
longhands, read inline and from stylesheets as one
property family under the same cascade as the isolation,
each axis on its own, reduced to the canonical keyword
or pair — each axis ``auto``, ``contain``, or ``none``,
an all-``auto`` value riding as the reset it is); in a
browser the properties do not inherit and apply to inline
elements and images too, but this reader carries them at
block level as it carries the isolation, so a container's
overscroll behaviour is stamped on each text block inside
it, the nearest stated overscroll behaviour winning whole
over a container's, a stated all-``auto`` value,
``initial``, or ``unset`` resetting it away while winning
its cascade, a longhand reset winning its axis beside the
other axis's keyword, and ``inherit`` taking the enclosing
container's stamped overscroll behaviour, a longhand
``inherit`` only its axis of it, neither undoing a
contained container, and an overscroll behaviour stated on
an inline element or an image alone not read; ``smooth``
is not a value of this property, so it states nothing and
takes no part in the cascade, and ``url()``, ``var()``,
``calc()``, more than two keywords in the shorthand, more
than one in a longhand, any other value, and an
overscroll behaviour stated on the html/body page frame,
an inline element, an image, a table, or a table cell
state nothing either; the containment only shows where
the block is a scroll container — a stated ``overflow:
scroll`` or ``auto`` whose contents exceed the box the
reader gives it — so an overscroll behaviour on a plain
block changes nothing visible; the reader re-validates
the canonical keywords before emitting them, and the
print stylesheet's reset still wins over the emitted
declaration), a stated
scroll snap type (``scroll-snap-type``, read inline
and from stylesheets under the same cascade as the
isolation, reduced to the canonical
axis-and-strictness pair — ``x``, ``y``, ``both``,
``block``, or ``inline`` with ``mandatory`` or
``proximity`` always beside it, a bare axis riding
with the ``proximity`` it states, a stated ``none``
riding as the reset it is); in a browser the
property does not inherit and applies to inline
elements and images too, but this reader carries it
at block level as it carries the isolation, so a
container's scroll snap type is stamped on each text
block inside it, the nearest stated scroll snap type
winning whole over a container's, a stated ``none``,
``initial``, or ``unset`` resetting it away while
winning its cascade, and ``inherit`` taking the
enclosing container's stamped scroll snap type,
neither undoing a snapping container, and a scroll
snap type stated on an inline element or an image
alone not read; a strictness alone, an axis twice, a
strictness before its axis, ``none`` beside a
strictness, more than two keywords, ``revert``,
``url()``, ``var()``, ``calc()``, any other value,
and a scroll snap type stated on the html/body page
frame, an inline element, an image, a table, or a
table cell state nothing either; the snap
positions of its contents are read beside it
(``scroll-snap-align``, ``scroll-snap-stop``,
``scroll-margin``, and ``scroll-padding``
below; their kin are not)
— so the snapping
only shows where the block is a
scroll container — a stated ``overflow: scroll`` or
``auto`` whose contents exceed the box the reader
gives it — so a scroll snap type on a plain block
changes nothing visible; the reader re-validates the
canonical keywords before emitting them, and the
print stylesheet's reset still wins over the emitted
declaration), a stated scroll snap alignment
(``scroll-snap-align``, read inline and from
stylesheets under the same cascade as the scroll
snap type, reduced to the canonical keyword or
keyword pair — ``start``, ``end``, or ``center``
once for both axes or twice for the block axis
then the inline axis, ``none`` allowed beside a
stated alignment for the axis that snaps nowhere,
a stated ``none`` alone riding as the reset it
is); in a browser the property does not inherit
and applies to inline elements and images too, but
this reader carries it at block level as it
carries the scroll snap type, so a container's
alignment is stamped on each text block inside it,
the nearest stated alignment winning whole over a
container's, a stated ``none``, ``initial``, or
``unset`` resetting it away while winning its
cascade, and ``inherit`` taking the enclosing
container's stamped alignment, neither undoing an
aligning container, and an alignment stated on an
inline element or an image alone not read; more
than two keywords, ``revert``, ``url()``,
``var()``, ``calc()``, any other value, and an
alignment stated on the html/body page frame, an
inline element, an image, a table, or a table cell
state nothing either; the alignment only shows
where the block sits inside a scroll container
that states a scroll snap type, so an alignment on
a plain block changes nothing visible; the reader
re-validates the canonical keywords before
emitting them, and the print stylesheet's reset
still wins over the emitted declaration), a
stated scroll snap stop (``scroll-snap-stop``,
read inline and from stylesheets under the same
cascade as the scroll snap alignment, reduced
to the canonical keyword ``always``, a stated
``normal`` alone riding as the reset it is); in
a browser the property does not inherit and
applies to inline elements and images too, but
this reader carries it at block level as it
carries the scroll snap alignment, so a
container's stop is stamped on each text block
inside it, the nearest stated stop winning
whole over a container's, a stated ``normal``,
``initial``, or ``unset`` resetting it away
while winning its cascade, and ``inherit``
taking the enclosing container's stamped stop,
neither undoing a stopping container, and a
stop stated on an inline element or an image
alone not read; ``none``, more than one
keyword, ``revert``, ``url()``, ``var()``,
``calc()``, any other value, and a stop stated
on the html/body page frame, an inline element,
an image, a table, or a table cell state
nothing either; the stop only shows where the
block sits inside a scroll container that
states a scroll snap type and the block states
a scroll snap alignment, so a stop on a plain
block changes nothing visible; the reader
re-validates the canonical keyword before
emitting it, and the print stylesheet's reset
still wins over the emitted declaration), a
stated scroll margin (``scroll-margin`` and
its ``scroll-margin-top``/``-right``/
``-bottom``/``-left`` longhands, read inline
and from stylesheets under the same cascade
as the scroll snap stop, each side cascading
on its own — the shorthand stating all four
sides, a longhand its one side, the other
sides keeping their initial zero where
nothing states them, declaration order and
``!important`` deciding per side — reduced to
one to four canonical lengths in em, each
clamped to 0–6em and collapsed as CSS
collapses the shorthand, a stated all-zero
margin alone riding as the reset it is); in a
browser the property does not inherit and
applies to inline elements and images too, but
this reader carries it at block level as it
carries the scroll snap stop, so a container's
margin is stamped on each text block inside
it, the nearest stated margin winning whole
over a container's, a stated all-zero margin,
``initial``, or ``unset`` resetting it away
while winning its cascade, a longhand reset
winning its side beside the other sides'
stated lengths, and ``inherit`` taking the
enclosing container's stamped margin, a
longhand's only its side of it, neither
undoing a margined container, and a margin
stated on an inline element or an image alone
not read; a percentage component (not a
scroll margin value in CSS), a negative or
unitless nonzero length, more than four
components, a keyword component, ``auto``,
``none``, ``revert``, ``url()``, ``var()``,
``calc()``, any other value, and a margin
stated on the html/body page frame, an inline
element, an image, a table, or a table cell
state nothing either, and more than one
component in a longhand states nothing the
same way;
the margin only shows where the block is
scrolled or snapped into view, so a margin on
a plain block changes nothing visible at rest;
the reader re-validates the canonical
shorthand before emitting it, and the print
stylesheet's reset still wins over the emitted
declaration), a
stated scroll padding (``scroll-padding`` and
its ``scroll-padding-top``/``-right``/
``-bottom``/``-left`` longhands, read inline
and from stylesheets under the same cascade
as the scroll margin, each side cascading on
its own — the shorthand stating all four
sides, a longhand its one side, the other
sides keeping their initial ``auto`` where
nothing states them, declaration order and
``!important`` deciding per side — reduced to
one to four canonical components collapsed as
CSS collapses the shorthand — lengths in em
each clamped to 0–6em, percentages kept as a
percentage of the scroll container each
clamped to 0–100%, an ``auto`` side beside
stated sides collapsing to the zero it asks
for, a stated all-``auto`` or all-zero padding
alone riding as the reset it is); in a browser
the property does not inherit and applies to
scroll containers, but this reader carries it
at block level as it carries the scroll
margin, so a container's padding is stamped on
each text block inside it, the nearest stated
padding winning whole over a container's, a
stated all-``auto`` or all-zero padding,
``initial``, or ``unset`` resetting it away
while winning its cascade, a longhand reset
winning its side beside the other sides'
stated components, and ``inherit`` — the
shorthand's or one longhand's — taking the
enclosing container's stamped padding, or
that side of it, neither undoing a padded
container,
and a padding stated on an inline element or
an image alone not read; a negative or
unitless nonzero component, more than four
components, any other keyword component,
``none``, ``revert``, ``url()``, ``var()``,
``calc()``, any other value, and a padding
stated on the html/body page frame, an inline
element, an image, a table, or a table cell
state nothing either, and more than one
component in a longhand states nothing the
same way; the padding only shows where the
block is itself a scroll container and its
contents are scrolled or snapped into view, so
a padding on a plain block changes nothing
visible at rest; the reader re-validates the
canonical shorthand before emitting it, and the
print stylesheet's reset still wins over the
emitted declaration), a stated scrollbar width
(``scrollbar-width``, read inline and from
stylesheets under the same cascade as the
scroll padding, reduced to the canonical
keyword ``thin`` or ``none``, a stated
``auto`` alone riding as the reset it is);
in a browser the property inherits and
applies to inline elements and images too,
but this reader carries it at block level
as it carries the scroll padding, so a
container's width is stamped on each text
block inside it, the nearest stated width
winning whole over a container's, a stated
``auto`` or ``initial`` resetting it away
while winning its cascade, and ``inherit``
— or ``unset``, which states the same for
an inherited property — taking the
enclosing container's stamped width,
neither undoing a slim-barred container,
and a width stated on an inline element or
an image alone not read; a length, more
than one keyword, ``revert``, ``url()``,
``var()``, ``calc()``, any other value, and
a width stated on the html/body page
frame, an inline element, an image, a
table, or a table cell state nothing
either; the width only shows where the
block is itself a scroll container — a
stated ``overflow: scroll`` or ``auto``
whose contents exceed the box the reader
gives it — so a width on a plain block
changes nothing visible and ``none`` hides
the bar only there, never the words; the
reader re-validates the canonical keyword
before emitting it, and the print
stylesheet's reset still wins over the
emitted declaration), a stated scrollbar
colour (``scrollbar-color``, read inline
and from stylesheets under the same
cascade as the scrollbar width, reduced
to two canonical colours — thumb then
track, each an allowlisted named colour,
``transparent``, ``currentcolor``, or
lowercase ``#rrggbb`` — a stated ``auto``
alone riding as the reset it is); in a
browser the property inherits, but this
reader carries it at block level as it
carries the width, so a container's pair
is stamped on each text block inside it,
the nearest stated pair winning whole, a
stated ``auto`` or ``initial`` resetting
it away while winning its cascade, and
``inherit`` — or ``unset``, which states
the same for an inherited property —
taking the enclosing container's stamped
pair, neither undoing a coloured
container, and colours stated on an
inline element or an image alone not
read; one or three colours, functional
or system colours, alpha hex forms,
``revert``, any other value, and colours
stated on the html/body page frame, an
inline element, an image, a table, or a
table cell state nothing either; the
colours only show where the block is
itself a scroll container, so colours
on a plain block change nothing visible
and never hide the words; the reader
re-validates the canonical pair before
emitting it, and the print stylesheet's
reset still wins over the emitted
declaration), a stated scrollbar gutter
(``scrollbar-gutter``, read inline and from
stylesheets under the same cascade as the
scrollbar colours, reduced to the canonical
``stable`` or ``stable both-edges``, in that
order however the book stated it, a stated
``auto`` alone riding as the reset it is);
in a browser the property does not inherit,
unlike the scrollbar width and colours
beside it, but this reader carries it at
block level as it carries the overflow, so a
container's gutter is stamped on each text
block inside it, the nearest stated gutter
winning whole over a container's, a stated
``auto``, ``initial``, or ``unset``
resetting it away while winning its cascade
— ``unset`` stating the initial value for a
property that does not inherit — and
``inherit`` taking the enclosing
container's stamped gutter, neither undoing
a stable-guttered container, and a gutter
stated on an inline element or an image
alone not read; ``both-edges`` alone,
``stable`` twice, ``auto`` beside another
keyword, a length, ``revert``, ``url()``,
``var()``, ``calc()``, any other value, and
a gutter stated on the html/body page
frame, an inline element, an image, a
table, or a table cell state nothing
either; the gutter only shows where the
block is itself a scroll container — a
stated ``overflow: scroll`` or ``auto``
whose contents exceed the box the reader
gives it — so a gutter on a plain block
changes nothing visible and it only ever
reserves space beside the words, never
hides them; the reader re-validates the
canonical gutter before emitting it, and the
print stylesheet's reset still wins over the
emitted declaration), a stated pointer shape
(``cursor``, read inline and from
stylesheets under the same cascade as the
scrollbar gutter, reduced to the one
canonical keyword, a stated ``auto`` alone
riding as the reset it is); in a browser
the property inherits, as the scrollbar
width and colours beside it do, and this
reader carries it at block level as it
carries the gutter, so a container's
pointer is stamped on each text block
inside it, the nearest stated pointer
winning whole over a container's, a stated
``auto`` or ``initial`` resetting it away
while winning its cascade and ``inherit``
or ``unset`` taking the enclosing
container's stamped pointer — ``unset``
stating the inherited value for a property
that inherits — neither undoing a pointing
container, and a pointer stated on an
inline element or an image alone not read;
a custom cursor image ``url(...)`` with or
without a fallback keyword and hotspot
coordinates, two keywords, a length,
``revert``, ``var()``, ``calc()``, any
other value, and a pointer stated on the
html/body page frame, an inline element,
an image, a table, or a table cell state
nothing either and fetch nothing; the
pointer only changes its shape over the
words, never hides or moves them; the
reader re-validates the canonical keyword
before emitting it, and the print
stylesheet's reset still wins over the
emitted declaration), a stated text selection
(``user-select``, read inline and from
stylesheets under the same cascade as the
pointer shape, reduced to the one
canonical keyword, a stated ``auto`` alone
riding as the reset it is); in a browser
the property does not inherit, unlike the
pointer beside it, but its ``auto`` value
still resolves against the parent — under
a ``none`` or ``all`` parent an ``auto``
block is used as ``none`` or ``all`` — and
this reader carries it at block level as
it carries the pointer, so a container's
selection is stamped on each text block
inside it, the nearest stated selection
winning whole over a container's, a stated
``auto``, ``initial``, or ``unset``
resetting it away while winning its
cascade — ``unset`` stating the initial
value for a property that does not
inherit — and ``inherit`` taking the
enclosing container's stamped selection,
neither undoing a ``none`` container,
which a block escapes only by stating
``text`` of its own, and a selection
stated on an inline element or an image
alone not read; a ``url()``, two keywords,
a length, ``revert``, ``var()``,
``calc()``, a vendor-prefixed spelling,
any other value, and a selection stated
on the html/body page frame, an inline
element, an image, a table, or a table
cell state nothing either and fetch
nothing; a stated ``none`` only stops the
words being selected in the reader — they
stay on the page, in search, and in the
plain text, and the reader's own controls
outside the block are unaffected; the
reader re-validates the canonical keyword
before emitting it, and the print
stylesheet's reset to ``auto`` still wins
over the emitted declaration so printed
words stay selectable and copyable), a stated touch action
(``touch-action``, read inline and from
stylesheets under the same cascade as the
text selection, reduced to its canonical
form, a stated ``auto`` alone riding as
the reset it is, ``none`` and
``manipulation`` standing alone, and the
pan and pinch keywords combining with at
most one x pan (``pan-x``/``pan-left``/
``pan-right``) and one y pan (``pan-y``/
``pan-up``/``pan-down``) beside an
optional ``pinch-zoom``, riding in
canonical order however the book ordered
them); in a browser the property does not
inherit — the gestures allowed over a
block are the intersection of the values
on it and its ancestors up to the
scrolling box — and this reader carries
it at block level as it carries the
selection, so a container's touch action
is stamped on each text block inside it,
the nearest stated value winning whole
over a container's, a stated ``auto``,
``initial``, or ``unset`` resetting it
away while winning its cascade —
``unset`` stating the initial value for
a property that does not inherit — and
``inherit`` taking the enclosing
container's stamped touch action, neither
undoing a ``none`` container, which a
block escapes only by stating a value of
its own, and a touch action stated on an
inline element or an image alone not
read; a ``url()``, a duplicate or
conflicting pan such as ``pan-x
pan-left``, a standalone keyword beside
another, a length, ``revert``,
``var()``, ``calc()``, a vendor-prefixed
spelling, any other value, and a touch
action stated on the html/body page
frame, an inline element, an image, a
table, or a table cell state nothing
either and fetch nothing; a stated
``none`` only changes which gestures the
browser handles over that block in the
reader — the words stay on the page, in
search, and in the plain text, and the
reader's own controls outside the block
are unaffected; the reader re-validates
the canonical form before emitting it,
and the print stylesheet's reset to
``auto`` still wins over the emitted
declaration), a stated font feature settings list
(``font-feature-settings``, read inline and from
stylesheets under the same cascade as the touch
action, reduced to its canonical form of at most
sixteen settings, each a quoted four-character tag
of ASCII letters and digits, lowercased, beside
the integer it is set to — a bare tag or ``on`` is
1, ``off`` is 0, a stated integer from 0 to 100
rides as stated — sorted by tag with a repeated
tag keeping its last stated value, a stated
``normal`` alone riding as the reset it is); in a
browser the property inherits, and this reader
carries it at block level as it carries the
scrollbar colours, so a container's settings are
stamped on each text block inside it, the nearest
stated list winning whole over a container's, a
stated ``normal`` or ``initial`` resetting them
away while winning its cascade, and ``inherit`` or
``unset`` taking the enclosing container's stamped
settings — ``unset`` stating the inherited value
for a property that inherits — neither undoing a
container, which a block escapes only by stating a
list of its own, and settings stated on an inline
element or an image alone not read; an unquoted or
wrong-length tag, a non-ASCII tag, an empty list
or trailing comma, a negative, fractional, or
over-100 number, more than sixteen settings,
``url()``, ``revert``, ``var()``, ``calc()``, a
vendor-prefixed spelling, any other value, and
settings stated on the html/body page frame, an
inline element, an image, a table, or a table cell
state nothing either and fetch nothing; the
settings only change which glyphs the reader's
font shows for that block — the words stay on the
page, in search, and in the plain text, and the
reader's own controls outside the block are
unaffected; the reader re-validates the canonical
form before emitting it, and the print
stylesheet's reset to ``normal`` still wins over
the emitted declaration), a stated font variation
settings list (``font-variation-settings``, read
inline and from stylesheets under the same cascade
as the feature settings, reduced to its canonical
form of at most sixteen axes, each a quoted
four-character tag of printable ASCII with its
case preserved — a registered axis is lowercase, a
custom one uppercase, and the two are different
axes — beside the finite number it is set to,
bounded to -10000 to 10000 and written plainly
with no exponent and no trailing zeros, sorted by
tag with a repeated tag keeping its last stated
value, a stated ``normal`` alone riding as the
reset it is); this reader carries it at block
level as it carries the feature settings, so a
container's settings are stamped on each text
block inside it, the nearest stated list winning
whole over a container's, a stated ``normal``,
``initial``, or ``unset`` resetting them away
while winning its cascade, and ``inherit`` taking
the enclosing container's stamped settings,
neither undoing a container, which a block escapes
only by stating a list of its own, and settings
stated on an inline element or an image alone not
read; an unquoted or wrong-length tag, a tag
carrying a quote, a backslash, or a control
character, an empty list or trailing comma, a
missing, non-finite, or out-of-bounds number,
more than sixteen axes, ``url()``, ``revert``,
``var()``, ``calc()``, a vendor-prefixed spelling,
any other value, and settings stated on the
html/body page frame, an inline element, an
image, a table, or a table cell state nothing
either and fetch nothing; the settings only change
which glyphs the reader's font shows for that
block — the words stay on the page, in search,
and in the plain text, and the reader's own
controls outside the block are unaffected; the
reader re-validates the canonical form before
emitting it, and the print stylesheet's reset to
``normal`` still wins over the emitted
declaration), a stated font language
override (``font-language-override``, read inline
and from stylesheets under the same cascade as
the feature settings, reduced to its canonical
form of one quoted tag of one to eight ASCII
letters and digits, uppercased however the book
cased it — registered OpenType language tags are
uppercase — with the padding spaces a registered
tag is stated with trimmed away, a stated
``normal`` alone riding as the reset it is);
this reader carries it at block level as it
carries the feature settings, so a container's
override is stamped on each text block inside
it, the nearest stated tag winning whole over a
container's, a stated ``normal`` or ``initial``
resetting it away while winning its cascade, and
``inherit`` and ``unset`` taking the enclosing
container's stamped override (the property
inherits), neither undoing a container, which a
block escapes only by stating a tag of its own,
and an override stated on an inline element or
an image alone not read; an unquoted or empty
tag, a tag over eight characters or with a space
inside it, a quote, a backslash escape, or a
non-ASCII character in it, more than one string,
``url()``, ``revert``, ``var()``, ``calc()``, a
vendor-prefixed spelling, any other value, and
an override stated on the html/body page frame,
an inline element, an image, a table, or a table
cell state nothing either and fetch nothing; the
override only changes which glyphs the reader's
font shows for that block — the words stay on
the page, in search, and in the plain text, and
the reader's own controls outside the block are
unaffected; the reader re-validates the
canonical form before emitting it, and the print
stylesheet's reset to ``normal`` still wins over
the emitted declaration), a stated font
kerning on a boxed block (``font-kerning``, read inline and from stylesheets under the same cascade as
the language override, reduced to its canonical form of the
one keyword ``normal`` or ``none``, lowercased however the
book cased it, a stated ``auto`` alone riding as the reset
it is — ``auto`` is the initial value, the reader letting
the font decide); this reader carries it at block level as
it carries the language override, so a container's kerning
is stamped on each text block inside it, the nearest stated
keyword winning whole over a container's, a stated ``auto``
or ``initial`` resetting it away while winning its cascade,
and ``inherit`` and ``unset`` taking the enclosing
container's stamped kerning (the property inherits), neither
undoing a container, which a block escapes only by stating a
keyword of its own, and kerning stated on an inline element
or an image alone stamping no block (a run inside the block
still carries its own stated kerning, as runs always have);
two keywords, a length, a quoted keyword, a backslash
escape, ``url()``, ``revert``, ``var()``, ``calc()``, a
vendor-prefixed spelling, any other value, and kerning
stated on the html/body page frame, an image, a table, or a
table cell stamp no block either and fetch nothing; the
kerning only changes how closely the reader's font fits that
block's letters — the words stay on the page, in search, and
in the plain text, and the reader's own controls outside the
block are unaffected; the reader re-validates the canonical
form before emitting it, and the print stylesheet's reset to
``auto`` still wins over the emitted declaration), a stated box
decoration break on a boxed block
(``box-decoration-break``, read inline and from stylesheets under the same cascade as
the isolation, reduced to its canonical form of the
one keyword ``clone``, lowercased however the
book cased it, a stated ``slice`` alone riding as the reset
it is — ``slice`` is the initial value, the decoration cut at the break as if the box were whole); this reader carries it at block level as
it carries the isolation, so a container's break behaviour
is stamped on each text block inside it, the nearest stated
keyword winning whole over a container's, a stated ``slice``
or ``initial``/``unset`` resetting it away while winning its cascade,
and ``inherit`` taking the enclosing
container's stamped break behaviour, neither
undoing a container, which a block escapes only by stating a
keyword of its own, and a break behaviour stated on an inline element
or an image alone stamping no block;
``auto`` and ``none`` (not values of this property), two keywords, a quoted keyword, a backslash
escape, ``url()``, ``revert``, ``var()``, ``calc()``, a
vendor-prefixed spelling, any other value, and a break behaviour
stated on the html/body page frame, an image, a table, or a
table cell stamp no block either and fetch nothing; the
keyword only shows where the block's decoration breaks, so a ``clone`` on a plain unboxed block changes nothing visible — the words stay on the page, in search, and
in the plain text, and the reader's own controls outside the
block are unaffected; the reader re-validates the canonical
form before emitting it, and the print stylesheet's reset to
``slice`` still wins over the emitted declaration), a stated hyphenation character on a text block (``hyphenate-character``, read inline and from stylesheets under the same cascade as the box decoration break, reduced to its canonical form of a quoted string of one to three punctuation or symbol characters, a stated ``auto`` alone riding as the reset it is — ``auto`` is the initial value, the mark shown where a word breaks across lines left to the reader); this reader carries it at block level as it carries the font kerning, so a container's mark is stamped on each text block inside it, the nearest stated mark winning whole over a container's, a stated ``auto`` or ``initial``/``unset`` resetting it away while winning its cascade, and ``inherit`` taking the enclosing container's stamped mark, neither undoing a container, which a block escapes only by stating a mark of its own, and a mark stated on an inline element or an image alone stamping no block; ``none`` and ``normal`` (not values of this property), an unquoted mark, a quoted word, a longer string, a backslash escape, ``url()``, ``revert``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and a mark stated on the html/body page frame, an image, a table, or a table cell stamp no block either and fetch nothing; the mark only shows where a word actually breaks, so it changes nothing visible on a block that never hyphenates — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical form before emitting it, and the print stylesheet's reset to ``auto`` still wins over the emitted declaration), a stated initial letter on a text block (``initial-letter``, read inline and from stylesheets under the same cascade as the box decoration break, reduced to its canonical form of a plain decimal size above zero and at most ten, optionally followed by an integer sink of one to ten, a stated ``normal`` alone riding as the reset it is — ``normal`` is the initial value, the first letter at the text's own size); this reader carries it at block level as it carries the box decoration break, so a container's size is stamped on each text block inside it, the nearest stated size winning whole over a container's, a stated ``normal`` or ``initial``/``unset`` resetting it away while winning its cascade, and ``inherit`` taking the enclosing container's stamped size, neither undoing a container, which a block escapes only by stating a size of its own, and a size stated on an inline element, an image, or a ``::first-letter`` rule alone stamping no block; ``none`` and ``auto`` (not values of this property), a zero, negative, or over-ten size, a non-integer or out-of-range sink, a third value, a signed, exponent, or leading-dot spelling, a quoted value, a backslash escape, ``url()``, ``revert``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and a size stated on the html/body page frame, an image, a table, or a table cell stamp no block either and fetch nothing; the size only ever sizes a first letter the book itself marks — no letter is invented, moved, or taken from the text, and where the browser does not support the property the block reads plain — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical form before emitting it, and the print stylesheet's reset to ``normal`` still wins over the emitted declaration), a stated text box trim on a text block (``text-box-trim``, read inline and from stylesheets under the same cascade as the initial letter, reduced to the one canonical keyword ``trim-start``, ``trim-end``, or ``trim-both``, a stated ``none`` alone riding as the reset it is — ``none`` is the initial value, the line box keeping its full leading); this reader carries it at block level as it carries the initial letter, so a container's trim is stamped on each text block inside it, the nearest stated keyword winning whole over a container's, a stated ``none`` or ``initial``/``unset`` resetting it away while winning its cascade, and ``inherit`` taking the enclosing container's stamped trim, neither undoing a container, which a block escapes only by stating a trim of its own, and a trim stated on an inline element or an image alone stamping no block; ``auto`` and ``normal`` (not values of this property), ``trim`` alone, a second keyword, a quoted value, a backslash escape, ``url()``, ``revert``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and a trim stated on the html/body page frame, an image, a table, or a table cell stamp no block either and fetch nothing; the trim only ever takes leading space away — no word is moved, hidden, or taken from the text, and where the browser does not support the property the block reads with its full leading — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical keyword before emitting it, and the print stylesheet's reset to ``none`` still wins over the emitted declaration), a stated text box edge on a text block (``text-box-edge``, read inline and from stylesheets under the same cascade as the text box trim, reduced to its canonical form of one keyword — ``text``, ``cap``, ``ex``, ``alphabetic``, ``ideographic``, or ``ideographic-ink`` — naming both edges or two naming the over edge then the under, two equal keywords riding as the one they name, a stated ``auto`` alone riding as the reset it is — ``auto`` is the initial value, the browser choosing the edge); this reader carries it at block level as it carries the trim, so a container's edge is stamped on each text block inside it, the nearest stated edge winning whole over a container's, a stated ``auto`` or ``initial``/``unset`` resetting it away while winning its cascade, and ``inherit`` taking the enclosing container's stamped edge, neither undoing a container, which a block escapes only by stating an edge of its own, and an edge stated on an inline element or an image alone stamping no block; ``none`` and ``normal`` (not values of this property), ``auto`` beside a keyword, a third keyword, a quoted value, a backslash escape, ``url()``, ``revert``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and an edge stated on the html/body page frame, an image, a table, or a table cell stamp no block either and fetch nothing; the edge only ever chooses where a trim aligns — no word is moved, hidden, or taken from the text, and where the browser does not support the property (or no trim is stated) the block reads as before — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical form before emitting it, and the print stylesheet's reset to ``auto`` still wins over the emitted declaration), a stated margin trim on a text block (``margin-trim``, read inline and from stylesheets under the same cascade as the text box trim, reduced to its canonical combination of ``block-start``, ``block-end``, ``inline-start``, and ``inline-end`` — any of the four, each at most once, single-spaced in that order however the book stated them — a stated ``none`` alone riding as the reset it is, ``none`` being the initial value, child margins standing as stated; this reader carries it at block level as it carries the text box trim, so a container's trim is stamped on each text block inside it, the nearest stated combination winning whole over a container's, a stated ``none`` or ``initial``/``unset`` resetting it away while winning its cascade, ``inherit`` taking the enclosing container's stamped trim, and neither undoing a trimmed container, an inline element or an image alone stamping no block; ``auto``, ``normal``, and ``revert`` (not values of this property), a repeated token, ``none`` beside another token, a quoted value, a backslash escape, ``url()``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and a trim stated on the html/body page frame, an image, a scene break, a table, or a table cell stamp no block either and fetch nothing; the trim only ever takes child margin space away at the container's edges — no word is moved, hidden, or taken from the text, and where the browser does not support the property the block reads with its margins standing — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical combination before emitting it, and the print stylesheet's reset to ``none`` still wins over the emitted declaration), a stated initial letter alignment on a text block (``initial-letter-align``, read inline and from stylesheets under the same cascade as the initial letter, reduced to the one canonical keyword — ``alphabetic``, ``hanging``, or ``ideographic``, lowercased however the book stated it — a stated ``auto`` alone riding as the reset it is, ``auto`` being the initial value, the alignment chosen from the script of the letter itself; this reader carries it at block level as it carries the initial letter, so a container's alignment is stamped on each text block inside it, the nearest stated keyword winning whole over a container's, a stated ``auto`` or ``initial``/``unset`` resetting it away while winning its cascade, ``inherit`` taking the container's alignment, neither undoing an aligned container; ``normal``, ``none``, and ``revert`` are not values of this property and state nothing, and a second keyword, a quoted value, a backslash escape, ``url()``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and an alignment on the page frame, an inline element, an image, a scene break, a table, or a cell stamp no block either and fetch nothing; the alignment only ever aligns a first letter the book itself marks — no letter is invented, moved, or taken from the text, and where the browser does not support the property the block reads at the automatic alignment — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical keyword before emitting it, and the print stylesheet's reset to ``auto`` still wins over the emitted declaration), a stated font palette on a text block (``font-palette``, read inline and from stylesheets under the same cascade as the margin trim, reduced to the one canonical keyword — ``normal``, ``light``, or ``dark``, lowercased however the book stated it — or a custom palette name as a bounded dashed identifier with its case preserved, the ``@font-palette-values`` rules that would define a custom name not read, so the name rides as stated and the browser resolves it only if defined there; a stated ``normal`` alone riding as the reset it is, ``normal`` being the initial value, the font's own default palette; this reader carries it at block level as it carries the margin trim, so a container's palette is stamped on each text block inside it, the nearest stated palette winning whole over a container's, a stated ``normal`` or ``initial``/``unset`` resetting it while winning its cascade and, the property inheriting, switching off a container's palette for that block, ``inherit`` taking the container's palette; ``none``, ``auto``, and ``revert`` are not values of this property and state nothing, and a second keyword or name, a global keyword beside another value, a quoted value, a backslash escape, ``url()``, ``var()``, ``calc()``, a vendor-prefixed spelling, an overlong or malformed dashed identifier, any other value, and a palette on the page frame, an inline element, an image, a scene break, a table, or a cell stamp no block either and fetch nothing; the palette only ever chooses among the colour font's own palettes — no colour is invented and no word is moved, hidden, or taken from the text, and where the browser or the font does not support the property the block reads in the font's own palette — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical keyword or bounded name before emitting it, and the print stylesheet's reset to ``normal`` still wins over the emitted declaration), a stated scroll anchoring on a text block (``overflow-anchor``, read inline and from stylesheets under the same cascade as the margin trim, reduced to the one canonical keyword ``none``, lowercased however the book stated it; a stated ``auto`` alone riding as the reset it is, ``auto`` being the initial value, anchoring left to the browser; this reader carries it at block level as it carries the margin trim, so a container's ``none`` is stamped on each text block inside it, the nearest stated ``none`` winning whole over a container's, a stated ``auto`` or ``initial``/``unset`` resetting it while winning its cascade but, the property not inheriting, not undoing a stilled container's stamp, ``inherit`` taking the container's ``none``; ``normal`` and ``revert`` are not values of this property and state nothing, and a second keyword, a global keyword beside another value, a quoted value, a backslash escape, ``url()``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and an anchoring on the page frame, an inline element, an image, a scene break, a table, or a cell stamp no block either and fetch nothing; the anchoring only ever tells the browser whether it may hold the scroll position against the block — no word is moved, hidden, or taken from the text, and where the browser does not support the property the block anchors as before — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical keyword before emitting it, and the print stylesheet's reset to ``auto`` still wins over the emitted declaration), a stated hyphenation limits on a text block (``hyphenate-limit-chars``, read inline and from stylesheets under the same cascade as the hyphenate character, reduced to one to three space-separated integers, each from 1 to 100, leading zeros and a leading ``+`` dropped however the book spelled them, the count of values as stated; a stated ``auto`` alone riding as the reset it is, ``auto`` being the initial value, the limits left to the reader and language; this reader carries them at block level as it carries the hyphenate character, so a container's limits are stamped on each text block inside it, the nearest stated limits winning whole over a container's, a stated ``auto`` or ``initial``/``unset`` resetting them while winning its cascade but not undoing a limited container's stamp, ``inherit`` taking the container's limits; ``none``, ``normal``, and ``revert`` are not values of this property and state nothing, and a fourth integer, a zero, negative, fractional, or over-100 value, a unit or percentage, a quoted value, a backslash escape, ``url()``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and limits on the page frame, an inline element, an image, a scene break, a table, or a cell stamp no block either and fetch nothing; the limits only govern where a word may break — no word is moved, hidden, or taken from the text, and where the browser does not support the property the block breaks by the browser's own limits — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical integers before emitting them, and the print stylesheet's reset to ``auto`` still wins over the emitted declaration), a stated consecutive-hyphenated-line limit on a text block (``hyphenate-limit-lines``, read inline and from stylesheets under the same cascade as the hyphenate character, reduced to one integer from 1 to 100, leading zeros and a leading ``+`` dropped however the book spelled them; a stated ``no-limit`` alone riding as the reset it is, ``no-limit`` being the initial value, no cap on consecutive hyphenated lines; this reader carries it at block level as it carries the hyphenate character, so a container's cap is stamped on each text block inside it, the nearest stated cap winning whole over a container's, a stated ``no-limit`` or ``initial``/``unset`` resetting it while winning its cascade but not undoing a limited container's stamp, ``inherit`` taking the container's cap; ``none``, ``normal``, ``auto``, and ``revert`` are not values of this property and state nothing, and a second integer, a zero, negative, fractional, or over-100 value, a unit or percentage, a quoted value, a backslash escape, ``url()``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and a cap on the page frame, an inline element, an image, a scene break, a table, or a cell stamp no block either and fetch nothing; the cap only governs how many lines in a row may end hyphenated — no word is moved, hidden, or taken from the text, and where the browser does not support the property the block breaks by the browser's own limit — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the canonical integer before emitting it, and the print stylesheet's reset to ``no-limit`` still wins over the emitted declaration), a stated hyphenation zone on a text block (``hyphenate-limit-zone``, read inline and from stylesheets under the same cascade as the hyphenate character, reduced to one bounded canonical length or percentage — lengths in the units the width conversion already reckons converted approximately to em and clamped to 0–10em, a percentage kept as a percentage of the line and clamped to 0–50%, at most two decimal places however the book spelled it; a stated ``0`` alone riding as the reset it is, ``0`` being the initial value, no zone at all; this reader carries it at block level as it carries the hyphenate character, so a container's zone is stamped on each text block inside it, the nearest stated zone winning whole over a container's, a stated ``0`` or ``initial``/``unset`` resetting it while winning its cascade but not undoing a zoned container's stamp, ``inherit`` taking the container's zone; ``none``, ``normal``, ``auto``, ``no-limit``, and ``revert`` are not values of this property and state nothing, and a negative or unitless nonzero value, a second value, a viewport unit, a quoted value, a backslash escape, ``url()``, ``var()``, ``calc()``, a vendor-prefixed spelling, any other value, and a zone on the page frame, an inline element, an image, a scene break, a table, or a cell stamp no block either and fetch nothing; the zone only governs whether a word near the line's end may break — no word is moved, hidden, or taken from the text, and where the browser does not support the property the block breaks by the browser's own zone — the words stay on the page, in search, and in the plain text, and the reader's own controls outside the block are unaffected; the reader re-validates the bounded canonical length or percentage before emitting it, and the print stylesheet's reset to ``0`` still wins over the emitted declaration), and
hidden content (a
stated CSS ``display: none``, inline or stylesheet class
under the same cascade, or the ``hidden`` attribute, hides
the element and its whole subtree from the extracted text —
a hidden list item consumes no number and a hidden cell
leaves the table grid; a stated display of any other read
one-word value shows the element, overriding ``hidden``;
a stated CSS ``visibility: hidden``, inline or stylesheet
class under the same cascade, withholds the element's own
words and pictures and inherits until a descendant states
``visibility: visible`` again, while keeping its place — a
hidden list item still consumes its number and a hidden
cell stays in the grid empty; ``visibility: collapse``
removes a table row, row group, or cell from the grid with
its subtree and elsewhere reads as hidden; a stated CSS
``opacity`` of zero (or below, clamped as a browser clamps
it), inline or stylesheet class under the same cascade,
withholds the element's words and pictures while keeping
its place the same way, and nothing inside it shows again
— opacity multiplies down the tree, so a descendant
stating ``visibility: visible`` or its own ``opacity: 1``
stays out; a partial opacity shows at full strength,
fading not being rendered, and the stated number is never
kept; ``inherit`` and ``calc()`` are not read;
multi-keyword display values are not read), and a stated text direction (``dir="rtl"``/
``dir="ltr"`` or CSS ``direction: rtl``/``ltr`` inline or
stylesheet class under the same cascade, CSS beating the
``dir`` hint as a presentational hint; inherited from the
html/body, a container, a list, or a table/row until a
nested element states the other direction, and back again
after it; carried as ``rtl``/``ltr`` on the block and the
table cell as well as the inline run, the reader emitting
one fixed ``dir`` attribute per allowlisted word;
``direction`` inherits with ``ltr`` its initial value, so
a stated ``initial`` states that ``ltr`` again, carried so
a nested reset inside an ``rtl`` container keeps its own
direction, a stated ``inherit``/``unset`` keeps the
enclosing value over a ``dir`` hint beside it, and
``revert``, a keyword beside another or twice, quoted or
functional values, and vendor-prefixed spellings state
nothing; the value only governs the directionality of
content the reader already renders, the bidirectional
algorithm itself being the browser's; ``dir="auto"`` — a guess from the first strong character —
and invalid values state nothing, and ``<bdi>``/``<bdo>``
are not read), and a stated CSS
``text-indent`` (inline or stylesheet class under the same
cascade; inherited from the html/body or a container, a stated
zero switching an inherited indent off; carried as ``indent``
for a stated positive length/percentage or ``hanging`` for a
stated negative one — the bibliography shape — on the block,
the reader showing one fixed indent per allowlisted word and
never keeping the stated length; a unitless nonzero value and
the ``hanging``/``each-line`` keywords state nothing), and a
stated CSS ``white-space`` (inline or stylesheet class under
the same cascade; inherited from the html/body or a
container, a stated ``normal``/``nowrap`` switching inherited
preservation off; carried as one allowlisted word on the
block — ``pre``/``pre-wrap``/``break-spaces`` preserving the
author's line breaks and runs of spaces in the plain text
and the segments, ``pre-line`` preserving the breaks while
space runs collapse, the reader showing one fixed
``white-space:pre-wrap`` per preserved block so a stated
``pre`` wraps long lines instead of overflowing the column
and ``nowrap``'s no-wrap showing is not rendered; a ``pre``
block preserves its breaks unstated, a stated
``normal``/``nowrap`` flattening it again; blank lines at a
preserved block's edges are dropped and at most one empty
line stands in a row inside it; a ``white-space`` on an
inline element or a table cell and the
``white-space-collapse`` longhand state nothing), and the author's own ``<br>`` line breaks (verse,
addresses, and signatures marked with ``<br/>`` and no CSS;
each line cleaned as flowing prose while a
source-formatting newline still collapses to a space, the
lines joining with a break in the plain text and the
segments, the reader showing one fixed
``white-space:pre-line`` per such block or table cell; in
links, emphasis, and list items, XHTML and HTML-fallback
alike, a stray ``</br>`` included as a browser reads it;
breaks at a block's edges dropped, a run of breaks inside
it at most one empty line, no attribute of the element
read), and the author's ``<hr>`` scene breaks (standing as
their own ``hr`` block between the scenes they separate, in
containers and inside paragraphs and list items, XHTML and
HTML-fallback alike; the block's plain text is ``* * *`` so
search and the reader agree, and the reader renders a bare
``<hr>`` with no attribute or style from the book; a run of
consecutive breaks collapses to one and a break at a
chapter's edge is dropped; a hidden break — ``display:
none``, the ``hidden`` attribute, ``visibility: hidden``,
stated zero opacity — stays hidden, a descendant stating
``visibility: visible`` shows again, and a break inside a
table cell or caption is only a separator between its words),
and ruby annotations (``<ruby>``/``<rt>`` kept as one
``EpubRuby`` group of base/annotation parts — ``<rb>`` is
base, ``<rtc>`` groups annotations, the ``<rp>`` fallback
parentheses are never read — the reader rebuilding a bare
``<ruby>``/``<rt>`` around the escaped parts with no
attribute or style from the book, the browser setting the
annotation over the base at its own default position, while
the plain text states ``base(annotation)`` so search agrees;
emphasis and vetted internal links inside or around the base
or the annotation survive and are vetted like any other, in
table cells, XHTML and HTML-fallback alike, sloppy HTML
closing a base/annotation by implication and an unclosed
ruby ending with its block; a hidden ruby or annotation
stays hidden, a stray ``<rt>`` is an annotation with no
base, and complex double-sided ``<rtc>`` grouping and
nested ruby flatten to annotations in order),
and collapsible sections (``<details>``/``<summary>`` kept
as one ``EpubDetails`` group whose plain text is the
summary's words then the content blocks' words — the first
``<summary>`` child is the always-visible label wherever
it sits, a second summary and a summary nested in a
container are ordinary content, content stated before the
summary is still content shown after the label, a stray
summary is an ordinary paragraph, and a section with no
summary carries no label blocks — the reader rebuilding a
bare ``<details>``/``<summary>`` carrying only the book's
stated ``open`` by presence, no other attribute or style
from the book, the browser's own disclosure folding the
content with no script at the reader's own styling and
supplying its default label when none is stated, while
search reads summary then content; emphasis, vetted
internal links, and images inside the summary or the
content survive and are vetted like any other, nested
sections and sections in containers, list items, and
paragraphs included, XHTML and HTML-fallback alike, sloppy
HTML closing a section with its item and an unclosed
section or summary ending with its chapter; a hidden
section, label, or content — ``display: none``, the
``hidden`` attribute, ``visibility: hidden``, stated zero
opacity, stylesheet rules, skipped markup — stays hidden,
empty sections are dropped and nesting past eight levels
flattens into the enclosing section so a hostile chapter
cannot flood the page with widgets, and a section inside
a table cell or caption flattens into it, summary then
content separated by spaces),
and captioned figures (``<figure>``/``<figcaption>`` kept as one
``EpubFigure`` group whose plain text is the content blocks'
words with the caption's words where the book places the caption
— the first ``<figcaption>`` child is the caption, before the
content, after it, or between blocks as stated, a second
figcaption and a figcaption nested in a container are ordinary
content, a stray figcaption is an ordinary paragraph, a figure
stating no caption is not grouped at all, and a stated but
hidden or empty caption carries no caption blocks — the reader
rebuilding a bare ``<figure>``/``<figcaption>`` with no
attribute or style from the book, at the reader's own styling,
an image directly in the figure or its caption showing its
alternative text only as alternative text and never as a second,
invented caption beside the book's own, while search reads
content and caption in the book's order; emphasis, vetted
internal links, and images in the caption or the content survive
and are vetted like any other, nested figures and figures in
containers, list items, paragraphs, and sections included, XHTML
and HTML-fallback alike, sloppy HTML closing a figure with its
item and an unclosed figure or caption ending with its chapter;
a hidden figure, caption, or content — ``display: none``, the
``hidden`` attribute, ``visibility: hidden``, stated zero
opacity, stylesheet rules, skipped markup — stays hidden, empty
figures are dropped and nesting past eight levels flattens into
the enclosing flow so a hostile chapter cannot flood the page
with figure boxes, and a figure inside a table cell or caption
flattens into it, content and caption separated by spaces; the
figure's own layout and styling are not read)
for footnote
markers and formula indices, nested,
around and inside links and table cells, wrapping whole
blocks, in XHTML and HTML-fallback chapters alike (an unclosed
tag ends with its block or cell) — and the reader rebuilds it around
escaped text, plain text for search unchanged except a
preserved block's own line breaks, which its plain text
keeps; a list item
carries only ``ul``/``ol``, whether it opens its list, and for an
ordered list the marker number counted at extraction from
``start``/``value``/``reversed`` (nested lists count separately;
a multi-paragraph item counts once, later paragraphs are
continuations; a reversed HTML-fallback list with no start
numbers in order), the reader rendering the bounded integer,
never the book's attribute text; the marker style survives as
one of ten allowlisted words (decimal, decimal-leading-zero,
lower/upper-alpha, lower/upper-roman, disc, circle, square,
none) from the ``type`` attribute (case-sensitive codes, a hint
any rule beats) or CSS ``list-style-type`` inline/stylesheet
under the alignment cascade — the ``list-style`` shorthand
stating it together with the position, expanded to the two
longhands in declaration order and resetting an omitted
type to ``disc`` — an item's own stated style winning
over its list's and otherwise inheriting it; marker images
other than ``none`` and custom counter styles are not read,
a shorthand naming one stating nothing at all;
a definition term/description carries only its allowlisted kind
(``dt``/``dd``; a paragraph inside one is that term or
description, unclosed terms close as browsers read them), the
reader grouping consecutive terms and descriptions into one
definition list so the pairing survives —
under
chapter/byte/text caps, with hrefs confined to the archive, entity
declarations refused per chapter, and bad chapters skipped with a
note; each chapter's embedded PNG/JPEG/GIF/WebP/SVG images are shown
where the chapter places them in reading order (the chapter flow
interleaves paragraphs and images; an image inside a paragraph
splits it there, and a dropped or over-cap image vanishes from the
flow), addressed by index (`GET /image/<work-id>/<index>`, never a
path), and served only when the reference resolves inside the
archive, the manifest does not contradict the member's type, and
either the member's magic bytes match the claimed raster type or,
for SVG, the member — or an inline `<svg>` drawing in the chapter
(in an HTML-fallback chapter too, its camelCase names restored
after HTML parsing lowercases them), kept only as its rebuild,
while an `<svg>` wrapping an `<image>`
yields that raster instead — parses as a bounded SVG document (2 MiB,
10,000 elements, depth 64) that is rebuilt from an allowlist of
drawing elements and presentation attributes — script, event
handlers, foreign content, animation, filters, and every external
reference stripped, links unwrapped, references surviving only as
same-document fragments, inert `<style>`/style declarations kept —
and served only as that rebuild, never as the book's bytes, under
a 200-image / 8 MiB-per-image cap with `nosniff` and a sandbox
policy; the
reader shows a contents list with chapter anchors, and a link
inside the book is clickable only when it resolves, inside the
archive, to a chapter of the reading order — a fragment-only
reference points at its own chapter, and any other target
(external address, scheme, escaping path, a file outside the
reading order, past the 5,000-link cap) reads as plain text; the
anchor is built from the vetted chapter index, never from the
book's href, which is cleared after vetting), PDF opened in
place as the text its pages show plus the raster images each page
paints (`pdf_text`: page-tree order, strings decoded through each
font's ToUnicode map when present, only text-showing and
image-painting operators read from content streams — no layout —
under object/page/per-stream/total/text caps (object parsing
is one forward scan: a body past 1 MiB, a raw stream past twice
the decoded cap, or objects past a 128 MiB retained budget are
skipped, and numbers stated with more than ten digits are
refused rather than converted), page
dictionaries in compressed object streams included, bad pages
noted while the rest reads, encrypted files refused, and a scanned
PDF reading as its page images). The document outline shows as a
contents list and each page's internal links are listed by target
page, both jumping to a page anchor the reader builds from the
vetted page number alone. A link annotation (`/Subtype /Link`) or
outline entry vets only when its destination — an explicit array
(`[page /XYZ …]`, `[page /Fit]`, or an in-range 0-based page
number), a `/GoTo` action's `/D`, or a named destination from the
catalog name tree (`/Names` → `/Dests`) or legacy `/Dests`
dictionary, each possibly behind a reference or wrapped in a
`/D` dictionary — resolves to a page object in the book's own
page tree. Every other action (URI, Launch, RemoteGoTo,
JavaScript, …) is dropped with its target: never clickable, and
the target string is never kept in the extracted data. Outline
titles decode as PDFDocEncoding or UTF-16, are cleaned, capped,
and escaped; an entry with no readable title or unvetted
destination is dropped while its children and siblings still
read. Bounds: 5,000 links per book (one per distinct target page
per page, since an annotation carries no text and no rectangle
is recovered), 1,000 annotations scanned per page, 2,000 outline
entries at depth at most 20 with titles capped at 500 characters,
10,000 named destinations, and loop-safe walks throughout, so a
hostile `/Next`/`/First` cycle ends. Jumps land on the target
page, not an exact spot on it. A painted image is listed only
when it can be served: invoked from the page's content stream (an
image merely sitting in resources is not shown) or painted inline
in it (`BI` … `ID` … `EI`, abbreviated dictionary keys translated
to the equivalent image dictionary, whitelisted keys only), in
painting order, one index per image however many pages paint it
(an inline image is keyed by a hash of its dictionary and bytes),
under a 200-image cap. Inline data has no declared length, so its
end is accepted only where the bytes decode as the dictionary
claims — image bytes containing the letters `EI` neither end the
picture early nor leak into the page text; an inline image that
cannot be decoded here is skipped to the first `EI` marker and
not listed. JPEG streams (DCTDecode) are served as they
are once their magic bytes agree; CCITT fax images
(CCITTFaxDecode: Group 3 one- and two-dimensional and Group 4,
the usual scanned-page encoding; `/K`, `/Columns`, `/BlackIs1`,
`/EndOfLine`, and `/EncodedByteAlign` honoured, runs bounded by
the stated columns, two-dimensional rows decoded in time
proportional to the stated size — the reference row's changing
elements are walked once, never rescanned per mode code — a
non-bilevel or non-gray header refused)
decode to PNG; raw/Flate/LZW samples (gray, RGB,
CMYK, indexed; 1–16 bits per component; PNG/TIFF predictors undone;
an SMask of matching size kept as alpha; an inverted `/Decode`
range flipped) are re-encoded as PNG by the reader itself, under
dimension (20,000), pixel (16M), and served-size (8 MiB) caps
derived from the declared header before any stream is decoded.
A painted image mask (the one-bit stencil a scanned page is
often stored as; raw, Flate/LZW, or CCITT samples, `/Decode`
`[0 1]` painting on zero bits and `[1 0]` reversing it) is
served as black where the stencil paints and transparent
where it does not — the fill colour it was painted with is
not recovered — and an explicit `/Mask` stencil on a picture
becomes its alpha, sampled nearest-neighbour onto the
picture's size; a colour-key `/Mask` array (per-component min/max ranges over raw sample values, indexed keys over the palette index, inline images included) becomes transparency for pixels inside every range, a malformed array ignored like a broken stencil and JPEG/CCITT pictures staying opaque, and
a header claiming a stencil it cannot be (more than one bit,
a colour space, a JPEG) is refused. JPEG 2000 images decode in
the subset the decoder names (LRCP/RLCP progression, no POC,
packed packet headers, tile-header overrides, segment-splitting
code-block styles, or JP2 palette/component mapping; a stated
/ColorSpace outranks the JP2 colour box, /BitsPerComponent and
/Decode are ignored except on a mask, /SMaskInData keeps the
opacity channel); JBIG2 beyond generic, arithmetic
symbol/text, halftone and generic refinement regions, and images inside form XObjects are not
listed rather than shown broken; JBIG2 immediate generic
regions, MMR or arithmetic-coded with typical prediction and
the extended template, and arithmetic-coded symbol
dictionaries/text regions (every reference corner, strip
heights 1/2/4/8, transposed or not, dictionary in
`/JBIG2Globals` or the page stream), and pattern
dictionaries/halftone regions (MMR or arithmetic collective
patterns, Gray-coded gray-scale bitplanes on a grid at any
offset or angle, skip mask for cells falling entirely outside
the region), decode
(segment headers validated, five combination operators over
the page default pixel, T.88 1-is-black turned round into PDF
samples), generic refinement regions (templates 0 and 1 against an
intermediate region's bitmap, typical prediction included), refined text instances (a
stamped bitmap re-coded against its dictionary symbol) and
refinement/aggregate dictionary symbols (a new symbol
re-coded against an earlier one, or stamped together from
several, refined instances included) decode, and
Huffman-coded symbol dictionaries/text regions decode too
(standard tables B.1 to B.15, custom tables segments,
collective bitmaps MMR-coded or uncompressed, the run-coded
symbol ID table, refined instances included, their
refinement bitmaps arithmetic-coded in stated-size blocks;
a truncated Huffman stream is refused, never padded), and
Huffman refinement/aggregate dictionary symbols decode too
(instance counts from the selected or a custom table,
fixed-length symbol IDs, aggregates stamped under the
standard tables, a single symbol re-coded against an
earlier one in its stated-size block); a stream that does not decode as its header claims
is refused at serve time. Images are addressed by index
(`GET /image/<work-id>/<index>`, shared with EPUB) with `nosniff`
and a sandbox policy, shown where the page paints them: the page
flow interleaves its lines and images in content-stream (drawing)
order, which is not visual position or layout; a second painting
of one image on a page keeps its first place, an unservable
painting vanishes from the flow, and registration follows
invocation order over the whole page regardless of the text
budget, so a listed index is always the index serving re-derives.
Other formats are downloaded as
verified bytes for a local reader app. It never fetches
from peers — a catalog-only work says so, and syncing remains the
operator's explicit action. Catalog metadata is untrusted input:
fields are HTML-escaped, downloads are attachments with `nosniff`
and a sandbox policy, and pages carry a no-script
Content-Security-Policy. The reader binds loopback by default and,
when so bound, refuses non-loopback `Host` headers — the whole
host is judged (`localhost` or a literal loopback address in any
resolver spelling), never a prefix, so a public name like
`127.evil.example` rebound to 127.0.0.1 cannot read the shelf
through the operator's browser. Binding beyond loopback publishes every held
work to whoever can reach the port; serving peers is `serve`.

Reading progress (want/reading/finished, percent, bookmark note) is
the reader's personal state in `reading.json` beside the node:
local only, never signed, synced, gossiped, or bundled. Saving it
(`POST /progress/<work-id>`) is one of the reader's two
state-changing routes and requires a per-process form token
embedded in its pages,
because the Host guard alone cannot stop another website posting a
form to 127.0.0.1. Entries are bounded and validated; a corrupt
file loses bookmarks, never books. Because the file can arrive via
a restored backup or a copied shelf, loading treats it as hostile
input: a 32 MiB cap before parsing, deeply nested JSON refused
rather than crashing, exactly the written fields with
status/percent in agreement (finished means 100%, 100% means
finished, progress on a want-to-read work means reading), a
timestamp more than a day in the future refused, the newest of
duplicate entries for one work kept, junk entries unable to crowd
real bookmarks out of the bounded scan, and note control
characters cleaned. Saving writes an exclusively created
temporary file (mode 0600) in the shelf directory and renames it
over `reading.json`, so a symlink planted at a predictable
temporary name is never followed and the saved file is never a
symlink; a failed save rolls the in-memory state back to match
disk.

Display settings — text size (`small`/`default`/`large`/
`extra-large`), typeface (`serif`/`sans`), line spacing
(`compact`/`default`/`relaxed`), theme (`system`/`light`/
`dark`), reading width (`narrow`/`default`/`wide` — the
column cap on a wide screen; on a phone every width is the
screen), text alignment (`left` — the usual ragged right,
and the appearance the reader always had — or `justified`, like
a printed book), and paragraph spacing (`compact`/`default`/
`relaxed` — three fixed steps for the gap between reading
paragraphs, the default step being the one-em paragraph margin
the reader always had), chosen on the `/display` page — are the same kind of
personal state, in `display.json` beside the node: local only,
never signed, synced, gossiped, or bundled, per shelf rather than
per person (there are no accounts). They style the reader's own
chrome and the text it extracts; sizes, colors, line spacing,
alignment, and paragraph margins a book states for itself
remain the book's where they reach the page as an inline style
on that block, which wins over the stylesheet (a stated
leading, alignment, or block margin is such a style), browser
zoom still works on top, a large or extra-large size prints
larger (13pt/15pt against the default 11pt), and the chosen
line spacing, alignment, and paragraph spacing apply when
printing too. Alignment and paragraph spacing scope to the
reading text (the article, plus the display page's two sample
paragraphs), never the chrome around it, and preformatted text
— a plain-text work — stays left-aligned and keeps its own
spacing either way. The theme is an
explicit choice over the system preference: `system` follows
`prefers-color-scheme`, `light` keeps the light chrome on a dark
system, and `dark` keeps the dark chrome on a light one, with
`color-scheme` following the choice for form controls and
scrollbars; forced-colours mode still wins over any theme, and
the theme never prints — paper stays black on white, at the
paper's own width whatever reading width is chosen. Saving
(`POST /display`) requires the same per-process form token as
progress. The same page carries a reset control that posts
`action=reset` to that same route — same token, same body cap —
and restores all seven defaults through the same atomic save;
resetting at the defaults succeeds unchanged, an unknown action
is refused, and no other state (books, reading progress) is
touched. Loading treats the file as hostile input like
`reading.json`: a 64 KiB cap before parsing, deeply nested JSON
refused, and the content must be exactly the seven written fields
holding allowlisted words — anything else (extra fields, wrong
types, a value shaped like CSS) falls back to the defaults
whole, because only the fixed words ever map to fixed stylesheet
classes and no file value is interpolated as style. The
exceptions are files written before a setting existed, holding
exactly the two older fields from before line spacing, the
three from before the theme, the four from before the reading
width, the five from before text alignment, or the six from
before paragraph spacing: they load with
the defaults they
predate rather than discarding the reader's earlier choice;
those legacy shapes are exact field sets too, so a file missing
any other field, or carrying an unknown one alongside, still
falls back whole. Saving writes an
exclusively created 0600 temporary file renamed over
`display.json`, and a failed save rolls memory back to disk.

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
- Import admission is budgeted like a sync, per import: at most
  256 curator keys the shelf has never seen and 10,000 newly
  accepted records/collections from them combined (known curators
  exempt), and at most 10,000 newly accepted records/collections
  from any single curator key, known or not (CLI
  `import-catalog --max-new-curators` / `--max-new-curator-items`
  / `--max-items-per-curator`; 0 admits none of that kind, -1
  disables that budget for a file the operator takes whole).
  Only newly accepted items count — duplicates, forgeries, and
  blocked/revoked material consume nothing — both budgets are
  checked before either is consumed, and an item one budget
  defers is counted once in the import report
  (`deferred_new_curator_items` / `deferred_curator_items`, with
  `deferred_new_curators` / `deferred_curators` the distinct keys
  and `new_curators` those admitted). Deferred items are not
  stored, and a manifest whose only vouching record was deferred
  is not kept either (counted in `deferred_manifests`); importing
  the same file again admits the next slice. Key statements, peer
  announcements, and holder statements are not budgeted — they
  carry their own caps, and a revocation must never wait behind a
  flood. This is a per-import rate limit, not a cumulative cap or
  a ban: blindly re-importing admits a flood in slices, so the
  deferral counts are the operator's decision point. The same
  budget binds the bundle embedded in a starter-commons package
  on `commons adopt`; adopting again admits the next slice.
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
  decline. Pruning — here and in a curator purge — answers from
  chunk reference counts the held/pending manifest dicts maintain
  on every mutation, so freeing one work costs that work's chunks,
  not a rescan of every chunk ID on the shelf; a chunk ID repeated
  inside one manifest counts once. Finding a curator's material
  to purge (block, revocation, rotation) likewise answers from
  curator indexes the record and collection dicts maintain on
  every mutation, so purging one key costs that key's material
  however many keys a sync or a shared blocklist carries, and
  only pending works that purge itself unvouched are dropped.
- A corrupt policy or declined file fails closed: the node refuses
  to start rather than silently widening back to pin-everything.
  Unknown policy fields are refused for the same reason, as are
  policy entries carrying terminal control characters (they reach
  the terminal in `policy show`), a declined list holding entries
  that are not work IDs (silently dropping one could drop an unpin
  decision and let sync re-pin the work) or more than 100,000
  works, a future-dated key statement or pledge in their files
  (ingest would refuse to learn the statement; a pledge dated in
  the future is not a commitment the operator made yet), and a
  trust list whose raw entry count passes its cap. Peer
  announcements load under a bounded scan (10,000 entries; the
  shelf never writes more than the 1,000 known-peer cap), and an
  announcement whose signed name carries terminal control or bidi
  characters never verifies, wherever it arrives from.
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

## 12. Replication health and holder statements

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
after 30 days. On load the caps bound what is kept, not what is
looked at: invalid, future-dated, and already-expired entries are
skipped without consuming a kept slot (within a bounded scan), so
junk placed ahead of real sightings cannot evict them, labels
that clean to the same string merge newest-per-field, and the
holder cap keeps the freshest sources. `health` reports, fewest first, each known work's
known copies — this shelf plus fresh served sources — as `orphan`
(none anywhere), `at-risk` (below `--min-copies`, default 3), or
`ok`, with claims shown but never counted. Sightings themselves are
local observation only — nothing about them is signed, gossiped, or
bundled — counts are of sources seen rather than proven independent
nodes, and a partial source counts as a source (multi-peer fetching
makes it useful) rather than a full copy.

Holder statements carry claims beyond sync partners. A statement is
a node signing, under its node key (never the curator key), the
sorted list of works it holds complete (at most 1,000), with
`created_at`/`expires_at` at most 30 days apart. Publishing is an
explicit operator action (`holders publish`, valid 7 days by
default); a node never creates its own statement unasked, because
the statement publishes what the shelf holds to everyone gossip
reaches. Statements relay on sync (in-process and `GET /holders`,
best-effort, at most 64 per sync) and in catalog bundles, are stored
at most one per node key (256 keys) in `holder_statements.json`,
and are pruned on expiry. Ingest refuses unverifiable, expired,
future-dated (over 1 hour of skew), structurally invalid (unsorted,
duplicated, or invalid work IDs), and older-than-held statements —
replay cannot resurrect works a shelf has dropped, and a newer
statement replaces the older wholesale. In `health`, a fresh
statement's works gain a `holder:<key-prefix>` claimed holder,
derived from the statements at report time so expiry and drops
take effect immediately. A claim is never counted as a copy: the
signature proves who claimed, not that chunks exist, and fresh
keys are free. What a claim buys is a lead — a shelf two hops away
says it holds the orphan; its peer announcement, if it made one,
says where to sync from.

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

Against a flood from *fresh* keys — which a per-key blocklist
cannot answer — sync applies a new-curator budget: per sync, at
most 256 curator keys this shelf has never seen may be admitted
(`--max-new-curators-per-sync`) and at most 10,000 newly accepted
records and collections from such keys combined
(`--max-new-curator-items-per-sync`); 0 admits no new curator (or
no new-curator item), -1 disables that half. A curator is known
when this shelf already holds their material, the pinning policy
names their key, a followed or pledged follow ID names it, or a
known curator's key statement names it as successor; the known set
is snapshotted when the sync's ingest begins (after its key
statements land), so a key admitted mid-sync stays new for that
sync. Known curators are exempt from that budget, and duplicates
and forgeries consume no budget. The fresh-key budget alone would
still let one known (or once-admitted) curator add up to the
100,000-record per-sync cap in a single round, so a second,
per-curator budget applies to every curator key, known or not:
per sync, each key may add at most 10,000 newly accepted records
and collections combined (`--max-items-per-curator-per-sync`;
0 admits no new item from any curator — already-held material
still completes fetching — and -1 disables it). The default
matches the fresh-key item budget, so no single key moves the
catalog by more in one round than all never-seen keys together
may. There is no exemption for policy-named or pledged curators:
deferral is not refusal, and a larger legitimate catalog simply
continues in slices over successive syncs. Both budgets are
checked before either is consumed, so an item one budget defers
spends neither, and it is counted once — under
`deferred_new_curator_items` when the fresh-key budget defers it,
else under `deferred_curator_items`, with `deferred_new_curators`
/ `deferred_curators` the distinct keys behind each; the two item
counts sum to the total deferred. Excess material is deferred,
not rejected: counted in the sync report (`new_curators` and the
deferral fields above; `sync-known` aggregates the item counts
across peers), not stored, and never wanted for fetching or
pinning. The defaults fit a starter commons in one round — a
fresh shelf sees every curator as new — and a larger catalog
continues over the next syncs. These are per-sync rate limits,
not cumulative caps or bans: re-syncing admits more, by design,
and the report is where the operator decides to block keys, pin
by curator, or lower a budget instead. Catalog-bundle import
carries the same two budgets per import (section 9), so a file
cannot do in one import what a peer cannot do in one sync. The
item budgets bound catalog growth, not download size, so a third,
fetch-byte budget bounds what one sync downloads: at most 2 GiB of
newly fetched verified chunk bytes by default
(`--max-fetch-mb-per-sync`; 0 fetches no new chunk bytes — catalog
only — and -1 disables it). A work whose still-missing chunks
would push the sync past the budget is deferred whole — counted
as `deferred_fetch_works` / `deferred_fetch_bytes`, its record
kept, nothing fetched for it — while smaller works later in the
round may still proceed, and `fetched_bytes` reports what the
round downloaded; `sync-known` aggregates these fields across
peers, each peer round budgeted separately. A pending partial
only pays for its missing chunks, bytes fetched for a manifest
that proves to be poisoning still count (the bandwidth was spent),
and a single work larger than the budget needs the operator to
raise it. This too is a per-sync rate limit: the disk budget
(`--max-storage-mb`) remains the cumulative bound.

## 14. Serving rate limits (local protection, not protocol)

A shelf served over HTTP paces its clients with token buckets
(`ratelimit.py`): per source IP and globally, catalog-shaped
requests (`/catalog`, `/peers`, `/info`, unknown paths; default
burst 20, refill 0.5/second per client, global burst 100 at
5/second) separately from chunk requests (`/chunk/<id>`; burst
300, 30/second per client, global burst 1,500 at 150/second),
plus a cap of 32 simultaneous connections (`httpserver.py`, shared
by the shelf, reader, and relay servers). The connection slot is
taken before a handler thread exists, so partial requests and TLS
handshakes count against the cap — a slow-loris client cannot pin
threads outside it — and the TLS handshake runs in the handler
thread under a 60-second socket-inactivity bound, never in the
accept loop, where one idle raw connection would stall every later
peer. A request both buckets allow consumes one token from each; a
denied request consumes nothing and is answered `429` with
`Retry-After` and a JSON `retry_after_seconds`; an excess
connection answers `503` over plain HTTP and is closed over HTTPS
(answering it would mean handshaking with a stranger in the accept
loop). Non-GET methods on the shelf answer `405` inside the same
rate limit. The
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

## 16. Proxy transport and TLS (transport options, not protocol)

Every outgoing connection may route through a SOCKS5 proxy:
sync (`sync --proxy socks5://host:port`, `sync-known --proxy ...`),
fetch-list downloads (`fetch-list --proxy ...`), and address
probes (`check-address --proxy ...`). Catalog, chunks, peer
gossip, downloads and redirects all travel through the proxy;
fetch-list keeps its checked-redirect and private-address rules
inside it, and a probe keeps refusing redirects there. Hostnames are sent to the proxy as names (SOCKS5 address
type 3) and resolved there — never locally — so `.onion` shelf
addresses work and peer names do not appear in local DNS lookups;
literal IPs travel as IPs. Only the no-authentication method is
offered; a proxy demanding username/password, credentials embedded
in the proxy address, a missing port, or a non-SOCKS5 scheme is
refused before anything dials. The handshake runs under one
deadline (dialing the proxy and every greeting/reply byte), so a
proxy dripping a byte inside each per-recv timeout cannot hold a
sync for as many timeouts as the reply has bytes; a nonzero
reserved byte or an empty bound address is refused. Destinations
are judged by the same helper that judges public addresses:
alternate IPv4 spellings travel as the address they name, never
as a name for the proxy's resolver to reinterpret, a scoped IPv6
destination is refused (its zone names this machine's link and
the packed form would silently drop it), and a hostname carrying
controls, bidi marks, or percent-encoding never travels. The
proxy's own host is validated however the config was built —
percent-encoded and bidi-carrying spellings refused, alternate
IPv4 spellings normalised to the address dialed, a scoped IPv6
proxy on this machine's link still usable. Environment proxy variables are
ignored for proxied connections — and for direct fetch-list
downloads and address probes too, so they cannot silently reroute
what the operator asked to dial directly. Failure is closed: a dead or refusing
proxy raises, and no request falls back to a direct connection.
HTTPS peers keep certificate verification against the peer's name
inside the tunnel. The private-address skip in `sync-known` and the private-address
refusal in `fetch-list` still apply through a proxy. A `.onion`
address is classified `onion` by reachability diagnosis:
reachable only through such a proxy, with no port forwarding
involved. What anonymity this gives is the proxy
network's property, not this protocol's: plain HTTP through a
proxy is readable at its exit unless the peer address is `.onion`
or HTTPS.

A shelf may serve over TLS (`serve --tls-cert cert.pem --tls-key
key.pem`, TLS 1.2 or newer), making its address `https://` and the
catalog and chunks unreadable on the path. Peers verify the
certificate against the system trust store, or — with
`sync --tls-ca cert.pem` — only against that pinned anchor, which
is how a home shelf with a self-signed certificate is authenticated;
the same pin applies inside a SOCKS5 tunnel. Verification is never
skipped: an unpinned self-signed shelf and a wrong pin are both
refused, and unusable certificate material at serve time is an
error, never a fall back to plain HTTP. Serving plain HTTP beyond
loopback warns the operator. TLS hides content, not the fact that
two addresses talked.

A home shelf with no certificate need not mint one by hand:
`serve --tls-auto [--tls-name <name-or-ip>]` generates a
self-signed certificate once (through the `openssl` command, whose
absence fails closed), stores the pair under `tls/` in the data
directory with the key owner-only, and reuses it on later serves so
the pin peers hold stays valid. The certificate covers
localhost/loopback plus each `--tls-name` (a DNS name or IP peers
will dial; wildcards and malformed names are refused before any
command runs, so a name cannot smuggle extra SAN entries), and
serve prints the certificate path and its SHA-256 fingerprint for
the operator to share/check over a trusted channel. Half a pair, an
expired certificate, a symlinked `tls/` path, or a requested name
the existing certificate does not cover refuse to serve, naming the
remedy (delete `tls/` and regenerate; peers re-pin). Coverage on
reuse is judged by exact subjectAltName entry — DNS names
lowercased without a trailing dot, IP addresses as addresses, so
equivalent spellings match and merely similar names/addresses do
not — against the entries the certificate tool prints for the
certificate it loaded. Reuse also re-tightens the key to
owner-only (and the folder where the platform allows) if
permissions were loosened since generation, refusing to serve if
the key cannot be restricted; a non-regular file at the
certificate or key path is refused by name. The fingerprint is
computed only from a regular file of at most 1 MiB, and a timeout
or failure running the certificate tool is a named refusal, never
a fall back. The private
key is never synced, bundled, or included in a shelf backup (the
`tls/` folder is unknown to backup and is skipped and reported).
Whoever can write the data directory can replace the pair; peers'
pins then fail until they re-pin, which is the detection, not a
prevention.

## 17. Shelf integrity audit (local, not protocol)

`doctor` audits one shelf's data directory read-only, directly on
disk and never by loading a node: loading creates the directory,
rewrites derived state, silently drops chunk files that no longer
hash to their name, and refuses to start on corrupt fail-closed
files (`trust.json`, `policy.json`, `declined.json`,
`pledges.json`, `key_statements.json`) — an audit must report all
of that unchanged instead. It never deletes, repairs, pins, dials,
or rewrites anything.

Checks: each state file present parses (size-capped) and its
entries verify — catalog records and collections by signature,
manifests structurally, fail-closed files by their own parsers,
key files for usability and loose permissions; every work with a
manifest streams its chunks in order, each chunk checked against
its name and expected length, the assembled bytes against the work
ID (missing, corrupt, and wrong-size chunks are distinguished from
a manifest that does not assemble into the work it names); pinned
works with no manifest are problems; pending partials are counted
with have/missing chunk counts; intact chunks no held or pending
manifest references are orphan warnings with their bytes; storage
on disk is compared with the operator's budget when one is given;
expired peer announcements and holder statements are counted.
Findings carry a severity (problem or warning) and a suggested
next step; individual examples are capped per check with the rest
counted. Exit code is 1 when problems were found and 0 otherwise —
warnings alone (orphans, staleness, over-budget) do not mean the
shelf is broken — and `--json` emits the same report for scripts.
Corrupt or hostile local state degrades to findings, never a
traceback, and untrusted strings are sanitized before the terminal.
The audit hashes every held byte, streaming one chunk at a time, so
memory is bounded and a large shelf takes a while. It is an audit,
not a repair: the narrow safe fix is `repair` (§20), and beyond
that, fixing a finding means syncing the work again from a peer or
restoring a backup (§18).

## 18. Shelf backup and restore (local, not protocol)

`backup <file>` writes one zip archive (`cypherlibrary-backup/1`)
of a shelf, read-only and directly on the data directory like
`doctor`, never loading a node — so a damaged shelf can still be
backed up, damage included. The archive's first entry is
`cypherlibrary-backup.json`, a manifest
`{"format", "created_at", "includes_keys", "files": [{"path",
"size", "sha256"}]}`; the listed files follow, deflated, streamed
and re-hashed while writing so a shelf file changing mid-backup
aborts it. Contents are an allowlist: the known state files
(`records.json`, `collections.json`, `manifests.json`,
`pinned.json`, `pending.json`, `peers.json`, `holdings.json`,
`holder_statements.json`, `trust.json`, `policy.json`,
`declined.json`, `pledges.json`, `key_statements.json`,
`reading.json`, `display.json`) and `chunks/<64 lowercase hex>`
files.
`curator.key`/`node.key` travel only with `--include-keys`; the
derived `fulltext_index.json` never travels (it is rebuilt from
the works). Unknown files and symlinks are skipped and reported,
never included or followed — including a file, or the `chunks`
directory itself, swapped for a symlink between the inventory and
the read: shelf files are opened relative to pinned directory
descriptors with `O_NOFOLLOW`, must still be the regular file the
inventory saw (device/inode/size), and a swap aborts the backup
rather than archiving outside content under a shelf name. The
inventory streams with a bounded skipped report (1,000 named, the
rest counted), the entry cap refuses during the scan, and the
total-size cap is decided from file sizes before any byte is
hashed. A directory with no state files is
not a shelf and is refused; an existing destination is never
overwritten, a destination inside the shelf is refused, and the
archive is written to a temporary file beside the destination
(owner-only, since it may hold keys and always holds personal
state) and moved into place only when complete.

`restore <file>` treats the archive as hostile input. The target
(`--data`) must not exist or be an empty directory; restore never
merges into or overwrites a shelf. Before extraction: entry-count
(200,000 — read from the zip end-of-central-directory, zip64
included, before the central directory is parsed into memory),
total declared uncompressed size (256 GiB), and manifest size
(64 MiB) caps; the manifest must parse with the exact format and
well-formed, duplicate-free entries, and its `created_at` may not
sit more than a day in the future; archive entries must match the
manifest exactly, with declared sizes agreeing. The archive file
itself must be a regular file (opened non-blocking, so a FIFO
refuses instead of hanging). Every path must be on the allowlist above, with key
files admitted only when the manifest's `includes_keys` is true;
absolute paths, `..`, backslashes, directory entries other than
`chunks/`, symlink entries, and encrypted entries refuse the
whole archive. Files then stream into a staging directory beside
the target while size and SHA-256 are verified against the
manifest; any mismatch aborts and removes the staging directory,
leaving the target absent or untouched. Only a fully verified
staging directory is renamed into place (an empty target
directory is removed first and restored if the rename fails; the
target is re-checked just before the rename, so a directory that
appeared or filled during extraction is never silently replaced),
restored key files, `reading.json`, and `display.json` are
written owner-only
(0600 from the first byte, whatever the umask), and the restored
`chunks` directory is 0755, never umask-writable. Other file modes
are not preserved: state returns at 0644 subject to umask. The CLI then
runs `doctor` on the restored shelf and exits 1 if the audit
finds problems; the files stay restored either way, because they
are what the backup held.

The archive is not encrypted: with `--include-keys` it is as
sensitive as the keys, and encrypting it is the operator's job.
The manifest hashes prove internal consistency — corruption,
truncation, and a file altered without its manifest entry are
caught — but nothing is signed, so rewriting a file and the
manifest together is not detected. A backup also faithfully
preserves a corrupt shelf; `doctor` before backing up and after
restoring is the check that says whether what was preserved is
healthy.

## 19. Local peer reputation (local, not protocol)

A shelf remembers, per peer address, only outcomes it observed
directly (`reputation.json`, derived state: corrupt contents load
empty, deleting it loses only ordering, backups leave it out):
catalog fetches that succeeded or failed, chunks whose bytes
hashed to the chunk ID asked for, and chunks whose bytes did not.
A missing chunk records nothing — in multi-peer fetching most
peers legitimately lack most chunks — and a catalog failure
through a SOCKS5 proxy is not blamed on the peer, since it may be
the proxy's. Entries are capped (1,000 addresses, stalest evicted)
and hostile entries (invalid or unprintable addresses,
boolean/negative counts, far-future timestamps that would pin a
peer in backoff, entries recording no observation at all) drop on
load, within a bounded scan; the newest duplicate of an address
wins, field combinations the writer cannot produce (a failure
streak longer than the failures counted, a failure time with no
failure) are restored to agreement rather than trusted, and
timestamps are validated as timestamps — never capped like
counters, which once turned every loaded stamp into January 1970
and silently erased backoff at every restart. Every score term
saturates, so a counter at its cap cannot pin a peer's place in
the dialing order through contrary observations. The address key
is canonical, not as written: host case, a trailing dot, the
scheme's default port, percent escapes in the host, every
IP-literal spelling the resolver accepts (`127.1`, `2130706433`,
`0x7f000001`, expanded or IPv4-mapped IPv6), and path dot
segments or unreserved percent escapes all name the same
endpoint and share one history, so re-announcing a respelling
does not shed backoff or score and respellings cannot fill the
capped file. A genuinely different path prefix stays a different
peer (shelves behind one reverse proxy are told apart by it; an
encoded slash and `;`-parameters are not folded). An address
carrying a query string is not recorded at all: a shelf base URL
has no query — sync appends `/catalog` after it, so the fetch
cannot reach the shelf — and folding it onto the bare address
would let a hostile announcement poison a healthy shelf's
history with failures that were never the shelf's.

The score orders dialing and nothing else: `sync-known` dials each
peer's best-known eligible address, better peers first (unknown
peers neutral), chunk fetching asks better-known peers first, and
an address with three or more consecutive catalog failures is
skipped for a bounded backoff (60 seconds, doubling per extra
failure, at most one hour; `sync-known --force` ignores it, and an
explicit `sync <url>` is never skipped). Success resets the
failure streak. `reputation list` / `reputation reset [address]`
inspect and forget it.

Reputation is never gossiped, bundled, or exported, and a good
score buys a peer nothing but being asked first: every record,
manifest, and chunk is verified exactly as for an unknown peer.
A shared score would be a Sybil and defamation machine — fresh
keys are free, and a score nobody here observed proves nothing.

## 20. Safe shelf repair (local, not protocol)

`repair` is the narrow fix after `doctor` (§17), directly on the
data directory and never by loading a node, for the same reason
doctor does not: loading would silently drop corrupt chunks and
refuse to start on corrupt state files. Dry run by default — the
report states exactly what would change and changes nothing —
and only `--apply` mutates. It suggests running `backup` first
and `doctor` after, and creates no backup itself.

Only provably safe changes are made. Chunk files are deleted
only when orphan (referenced by no manifest in `manifests.json`
or `pending.json`) or when their bytes do not hash to their name
(already unusable for every manifest; the manifest, pin, and
catalog record stay, so a later sync re-fetches the missing
chunks, and affected works are named). A hash-valid chunk of a
size a manifest does not imply is intact data under a mismatched
manifest and is kept, with the work reported. Orphan cleanup is
refused while any manifest entry or file is unreadable, because
then "referenced by nothing" cannot be proven. The state files
`records.json`, `collections.json`, `peers.json`, and
`holder_statements.json` are rewritten dropping only entries
that fail structural parsing or signature verification, plus
expired announcements/statements (a future-dated one is kept: a
clock problem is not provably garbage); every valid entry is
kept exactly as parsed. `pinned.json` drops only malformed
entries; a valid pin with no manifest is kept and reported,
never silently unpinned. Rewrites are write-then-replace in the
same directory, state files are size-capped before parsing, and
chunk hashing streams.

Everything else is reported, never touched: key files; the
fail-closed operator-choice files (`trust.json`, `policy.json`,
`declined.json`, `pledges.json`, `key_statements.json`), whose
corruption is named with the remedy and the consequence of
deleting them; `manifests.json`/`pending.json` content;
personal/derived state; unknown files; and symlinks, which are
never followed. A state file that is not parseable JSON at all,
is not a list, or exceeds the size cap is left exactly as it is
and reported as unrepairable by this command, with the remedy
(restore a backup, or move it aside and rebuild by syncing).
Repair is idempotent: a second `--apply` reports nothing to do.
Exit code is 1 when unrepairable problems remain — missing
chunks (repair cannot recover lost bytes; sync or a backup does
that), unreadable files, a missing shelf — and 0 when there is
nothing to repair or the repairs applied cleanly; a dry run
finding only repairable damage exits 0. `--json` emits the same
report for scripts, and untrusted strings are sanitized before
the terminal.

## 21. Bad-days drills (local rehearsal, not protocol)

`drill [--json] [mass-node-loss|key-compromise]` rehearses the two
network-shaped bad days end to end. It is dispatched before any
node is constructed, like `doctor` (§17): everything happens in
temporary directories with small synthetic works written for the
drill and in-process sync only — nothing dials the network, and
the operator's `--data` shelf is never opened, read, or created
(a nonexistent one stays nonexistent). Temporary directories are
removed even when a step fails. Each scenario returns structured
step results (name, passed, detail); the exit code is 0 only when
every step of every scenario run passes, 1 otherwise, and an
unexpected error inside a scenario is a failed step, not a
traceback. Drill identities are derived from public fixed seeds
so runs are deterministic; they are throwaway rehearsal keys and
must never sign anything real.

Mass node loss: an origin publishes two works and a collection,
four shelves replicate them, then the origin and three shelves
are deleted. A fresh reader syncing only from the survivor must
retrieve both works byte-identical and hash-verified, find them
by local search, and hold the collection; replication health
(§12) must flag both works at-risk, not safe, on survivor and
reader. A total-loss sub-case is set up before the loss: a work
only the origin holds, whose catalog record reaches a witness
shelf by bundle (§9). After the loss the witness must fail to
retrieve it (`get` raises), health must report it as an orphan
with zero known copies, and syncing from shelves that lack it
must conjure no bytes while the record stays searchable — if no
node keeps a work, it disappears, and the drill asserts the
software says so instead of faking success.

Key compromise: a curator publishes a legitimate work (also
catalogued by a second curator), a shelf pins it, and a thief
holding the leaked key — the same key; shelves cannot tell thief
from owner by signature — signs junk that reaches and pins on
that shelf. The owner revokes the key naming a successor (§15).
The revocation must propagate by sync to the shelf holding the
junk and by catalog bundle to a second such shelf, purge the
junk record and collection (and everything else the dead key
signed, legitimate records included, exactly as §15 documents),
leave the other curator's record and the pinned legitimate bytes
intact, leave already-pinned junk bytes pinned until `unpin`,
refuse the dead key's material on later syncs, let the successor
publish material that syncs and verifies, refuse signing with
the dead key, and refuse a later rotation that would revive it.

A drill is an in-process simulation on one machine. It proves
the mechanisms compose; it is not evidence of a living network,
of independent shelves, or of any real shelf's reachability.
Health counts sources seen serving verified chunks, so a lost
shelf keeps counting until its sighting expires — the drill
asserts the at-risk flag, not knowledge of the loss itself.

## 22. Starter-commons packages (curator tooling, not protocol)

- A **starter-commons package** (`cypherlibrary-starter-commons/1`,
  CLI `commons build/verify/adopt`) is one JSON file describing one
  collection: its identity (name, curator key, series and follow ID
  or legacy version ID, version), the works it lists with title,
  author, language, format, size, license, and provenance copied
  from their signed catalog records, totals (work count, total
  bytes), `built_at`, and an embedded catalog bundle (§9) filtered
  to this collection alone — every held version of the series, one
  chosen record per listed work (the collection curator's own
  preferred), and the manifests those records vouch for. Peer
  announcements, holder statements, and key statements are left
  out: the package describes a collection, and must not hand the
  adopter addresses to dial or claims about who holds what. No
  work bytes, no keys.
- **Build** is a curation gate. It refuses an unknown, forked,
  superseded, or empty collection, a listed work with no verified
  record on the building shelf, and any work whose chosen record
  states no license or no provenance — every reason listed at
  once. Duplicate listings in the signed collection are
  deduplicated with a warning; works the building shelf does not
  hold, or holds no vouched manifest for, warn but still package.
  The CLI never overwrites an existing file.
- **Verify** treats the package as hostile and touches no shelf:
  64 MiB cap before parsing, strict field/type validation (unknown
  fields are problems, not ignored), every embedded record and
  collection signature-verified, the header matched against the
  signed current collection, the works list matched against the
  signed list and against each work's record (license and
  provenance included), totals recomputed, duplicate works and
  unlisted records/collections/manifests refused. Strictness
  reaches inside the embedded bundle: unknown fields in an
  embedded record/collection/manifest, a stated derived ID that
  does not match its signed content, a non-list or non-empty
  peers/key-statements/holders section, a forked version history
  (two signed collections at one version, at any depth) or a
  broken predecessor chain, boolean totals, and license or
  provenance text with no visible character are all problems;
  deeply nested JSON is reported, not crashed on, and the
  problem/warning report is bounded. Cheap refusals precede
  expensive ones: the embedded sections are capped by what the
  package describes — one record and one manifest per listed
  work, one collection per version up to the header's, each plus
  one so the first extra entry is named for what it is — and an
  entry that cannot belong (a record for an unlisted or
  already-described work, a collection from another curator or
  series, a repeated or newer-than-header version, a manifest
  no verified record vouches for) is refused without a signature
  verification or a Merkle recomputation, so a package listing
  one work cannot spend a hundred thousand verifications on
  forged material it would never accept. A missing manifest or a
  record signed by another curator is a warning. Exit 1 on
  problems, 0 otherwise. Nothing is dialed, pinned, or imported.
- **Adopt** verifies first and refuses a problem package whole —
  nothing imported, nothing pledged — as it does when this shelf's
  blocklist or a known key statement refuses a signer. Otherwise
  it imports the embedded bundle catalog-only (§9) and pledges the
  follow ID (legacy: the version ID), reporting held/pending/
  missing works; the next sync does the fetching, subject to
  blocklist, revocation, and disk budget. Adopting twice is
  idempotent. A package the shelf has already moved past (it
  knows a newer version of the series) or holds one fork branch
  of is refused whole: the pledge tracks the current version, so
  adopting would commit the shelf to a different list than the
  package describes, or to nothing. License and provenance remain curator-asserted
  claims: verification proves they are present and signed, never
  that they are true.
- **Seed** (`commons seed`) pins the bundled starter collection:
  four short works written for CypherLibrary and dedicated to the
  public domain (CC0 stated in each work), published as a signed
  collection under the operator's curator key. Identical bytes on
  every shelf, so work IDs match; seeding is idempotent, and a
  stale own starter collection is updated in its own series.
  Seeding refuses before signing or pinning anything when the
  operator's key is blocked, revoked, or rotated away on this
  shelf, or their starter collection is forked, duplicated
  across series, or renamed; a work counts as already seeded
  only when the operator's newest record states the bundled
  metadata and the held bytes verify, so a wrong-rights record
  or a tampered chunk is repaired rather than called current
  (the operator's superseded own records for a seed work are
  removed locally). It is a starting point so a fresh shelf is
  not empty, not a curated library of classics.
- **Classics list** (`commons classics [--json]`,
  `cypherlibrary/classics.py`) is the curation step toward that
  library: thirteen named public-domain classics,
  Portuguese-language and world literature in the original
  languages, each with first-publication year, a curation note,
  and a rights basis — every author died in or before 1955, so
  a life-plus-70-years term has expired, with the warning that
  a modern translation or edition may still be copyrighted.
  Invariants are validated in code (no duplicates, death year
  bound, rights basis naming the death year and the translation
  warning, no download addresses in any field). The command
  prints the list and nothing else: no shelf is opened, read,
  or created, nothing is dialed, bundled, or downloaded.
  `commons classics --check [--json]` instead opens this
  shelf's catalog and reports each classic held, catalog-only,
  or missing, matched by stated title and author with accents
  and case aside (a subtitle head or a fuller author name
  matches; title alone never does). The matched records are
  shown with their stated titles and languages: a match is a
  catalog claim, not proof the bytes are the classic, and a
  translation cataloged under another title does not match.
  The check dials, pins, and changes nothing. The
  operator supplies copies (`add`, `add-many`, `fetch-list`)
  and checks the edition in hand. One curated source copy per
  classic (five tomes for Les Misérables) ships as
  `classics-fetch-list.json`, each entry stating its edition,
  license, and provenance and pinned by sha256 and size to the
  exact copy fetched and checked on 2026-12-16, when all
  thirteen classics (seventeen works) were shelved, signed as
  one collection, replicated to a second shelf, and served
  hash-identically from it after the origin was switched off;
  a fetch that returns different bytes fails the pin instead
  of signing them.
- **Classics collection** (`commons classics --publish
  [--json]`, mutually exclusive with `--check`) signs the
  classics this shelf actually holds as one followable
  collection, "CypherLibrary Classics", under the operator's
  curator key. Matching reuses the coverage check (stated
  title and author); only held matches are listed, one per
  classic in list order — a held edition stating the original
  language is preferred, otherwise the smallest work ID wins
  and the other held editions are reported as skipped.
  Catalog-only and missing classics are counted and left out.
  The signed description states the coverage ("X of 13",
  partial until all are held) and that the edition or
  translation in hand must be checked, with each record
  stating its license and provenance. Included works are
  pinned and un-declined. Publishing is idempotent like
  `commons seed`: the same held set under the same
  description signs nothing ("already-current"), a different
  set signs the next version of the same series, and it
  refuses before signing or pinning anything when no classic
  is held, the operator's key is blocked, revoked, or rotated
  away on this shelf, or their own classics collection is
  forked, duplicated across series, or renamed. Publishing
  asserts the operator checked the edition in hand; the
  signature proves the curator's claim, not that the bytes
  are the classic.

## 23. What the protocol does not do yet

No standing reachability for hole punching (integrated
hole punching carrying shelf traffic is a first slice above,
signed punch invites remove the hand-copying of address and
token in either direction, and a rendezvous/signaling server
exchanges those invites in band for shelves that opt in —
signed presences by exact key, introductions sealed to the
shelf — but `punch-serve`/`punch-sync`
still need both operators at roughly the same time inside the
window, keep nothing alive past it, and fail under
endpoint-dependent or carrier-grade NAT; UPnP/NAT-PMP/PCP port mapping traverses one
NAT; a shelf carrier-grade/double NAT still defeats can serve
through a relay instead — `relay-serve` run by someone reachable,
registration token shared with shelf owners it carries,
`serve --via-relay <url>` dialing out and long-polling for peer
requests, peers syncing from `<relay>/s/<shelf-id>` with the same
signed/hash-verified answers; the relay sees what it carries and
can withhold it, but cannot forge it, peer paths are allowlisted
to the five read-only shelf paths and rate-limited, handler
threads and socket inactivity are bounded, hostile field types
are refused, and a shelf id is the first 128 bits of a
  domain-separated SHA-256 of its secret — registration refuses
  an id that does not derive from the secret presented, so the
  address cannot be claimed with another secret after the relay
  prunes the shelf or restarts; a pre-derivation identity keeps
  its secret and moves once to the derived id on first load,
kept in an atomically written owner-only `relay.json`),
encryption is not yet the default for every shelf (TLS serving is
available, including generated self-signed material via
`serve --tls-auto`; plain HTTP remains an explicit operator
choice, not silently switched because peers must dial `https://`
and hold the pin), no
encryption of works, no storage proofs or replication incentives, no
in-place PDF/EPUB layout (EPUB images, SVG included after
sanitizing, show where the chapter places them in reading order,
not CSS layout or
positioning; PDF raster images show where the page paints them in content-stream order, not visual position; PDF JPEG 2000 images decode in the named subset (JP2 wrapper, codestream and packet headers, EBCOT tier-1 and wavelet reconstruction under hostile bounds) and JBIG2 decodes as generic regions (MMR or arithmetic-coded, typical prediction included); CCITT fax scanned pages decode), no signed
installer or package-index release yet (installing
the package provides a `cypherlibrary` command and
`read --open`, and `scripts/build_zipapp.py` builds
`cypherlibrary.pyz`, a deterministic single file that
runs every command with no install and nothing beyond
the Python 3.10+ standard library — but Python 3.10+
is still required, there is no auto-update, and the
fallback signing it relies on is not constant-time;
releases are reproducible allowlisted source archives
with a SHA-256 manifest, verified as hostile input with
caps that bind verify's own work (refused members count,
decompression budgeted, problem list capped, non-regular
files refused unread) — see RELEASE.md). See
[ROADMAP.md](../ROADMAP.md) and [THREAT_MODEL.md](THREAT_MODEL.md).
