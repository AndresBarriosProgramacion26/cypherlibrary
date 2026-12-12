# Threat Model — honest limits included

CypherLibrary resists the removal of works by removing the single
points where removal is usually applied. It does not make works
immortal, readers invisible, or volunteers untouchable. This document
says plainly which is which.

## What it resists

- **Single-server takedown.** There is no central server holding the
  collection. Seizing or switching off one node removes one shelf.
- **Account bans.** There are no accounts. A curator is a local key;
  nobody can revoke it, because nobody issued it.
- **Silent alteration.** Works are named by their hash and every chunk
  is verified. A node serving substituted pages is detected by the
  reader's own software, not by trusting the node.
- **Forged catalog entries.** Records and collections are signed. A
  forged or edited record fails verification and is refused during
  sync.
- **Search delisting.** Search runs over each node's local catalog
  copy. There is no search index to quietly edit for everyone.
- **Origin disappearance.** Once replicated, a work no longer needs
  its origin node or its curator to exist. The demo proves this.

## What it does not resist (v0.1, and some of it ever)

- **Universal deletion.** If every node that pinned a work deletes it
  or goes offline, the work is gone. "Uncensorable" means no single
  actor can erase a work that volunteers keep copying — not that
  copies exist by magic. Preservation still requires people.
- **A determined censor with local power.** A state can block peer
  traffic, seize a volunteer's machine, or punish hosting within its
  reach. Distribution across many jurisdictions raises the cost; it
  does not repeal physics or law where a volunteer lives.
- **Traffic observation.** Direct sync is plain HTTP between known
  peers: an observer can see which nodes talk and, on an unencrypted
  link, what they fetch. `sync --proxy socks5://host:port` routes
  outgoing sync through a local SOCKS5 proxy instead — hostnames
  resolved by the proxy (`.onion` shelves reachable, peer names out
  of local DNS), redirects kept inside the proxy, environment proxy
  variables ignored, and proxy failure closed (never a direct
  fallback). That moves the observation point; it does not remove
  it: the proxy network sees the traffic, plain HTTP is readable at
  a proxy exit unless the peer is `.onion` or HTTPS, announcing a
  clearnet address still publishes where a shelf lives, and
  `fetch-list`/`check-address` do not use the proxy yet. Treat the
  anonymity as exactly what the proxy network provides, no more.
- **Metadata lies.** Signatures prove who signed a record, not that
  its claims are true. A curator can mislabel a work's author, year,
  license, or provenance. The defence is pluralism: competing records,
  followed curators, and reader judgement — not protocol magic.
- **Spam and flooding.** Anyone can publish records and collections.
  Ingest caps bound each record, collection, manifest, and HTTP
  response, a work is pinned only after its assembled bytes verify,
  and a node can set a disk budget (`max_storage_bytes`, CLI
  `--max-storage-mb`) and a persisted pinning policy (`policy set`
  by language/tag/format/curator/collection/size — see
  `OPERATOR.md`) — see `ADVERSARIAL_REVIEW.md`. But there is still
  no reputation: a peer can offer many individually
  valid records, the default policy pins everything offered, and
  language/tag/format filters check curator-asserted metadata a
  spammer can fake — only curator/collection filters cannot be
  relabelled into passing. Pin selectively, by curator when it
  matters. A known bad curator can be blocked outright (`trust
  block <key>`): their records and collections are refused at sync
  and bundle import and purged from this shelf, so it stops
  re-serving them. A blocklist can be shared as a signed file
  (`trust export` / `trust import`), but adoption is preview-first
  and explicit (`--apply`), because the signature proves only who
  published the list: a hostile list applied blindly would be a
  censorship tool, so nothing auto-applies or gossips, and import
  always skips your own key and the publisher's. But blocking is
  per-key, not per-person — minting a new key is free, so this
  stops a known spammer, not spam, and a flood from fresh keys is
  bounded only by the ingest caps and your pinning policy.
- **Collection rollback and fork.** Updates are signed versions in
  a series; the highest version a shelf has seen is current, so a
  peer replaying an old version cannot roll a followed list back,
  and only the curator key can sign the next version. A series
  string copied by another key is that key's own list: followers
  name a list by `series@curator-key`, so the copy selects nothing
  for them. But whoever holds the curator key can sign a hostile
  update, or two versions at the same number (a fork — flagged,
  neither current, followers pin nothing from it until the curator
  publishes a new series). Revocation is the remedy for a stolen
  key; until it arrives, its updates are indistinguishable from
  the curator's.
- **Curator key compromise.** The holder of a curator key can sign
  a revocation (`key revoke`) or rotation (`key rotate`) that
  gossips on sync and in catalog bundles; shelves that learn a
  revocation refuse and purge everything the key signed (pinned
  bytes stay, other curators' records are untouched), rotation
  keeps earlier-dated material and refuses later-dated material,
  and revocation is terminal so the key cannot be rotated back to
  life. But a statement proves only that the signer held the key:
  a thief can revoke it (denial of service against the curator) or
  rotate it to an attacker's successor, and the first statement to
  reach a shelf wins the race. Record dates are signer-asserted,
  so after a rotation a thief can backdate junk — revocation, not
  rotation, is the compromise tool. A shelf that never syncs with
  one that learned the statement never learns it, and there is no
  pre-committed successor or recovery key yet: lose the key before
  revoking it and the pseudonym is simply gone.
- **Serving abuse.** `/catalog` and `/chunk/` are public by design
  (a shelf anyone may copy), so a reachable shelf paces clients:
  per-IP and global token buckets (catalog requests small, chunks
  generous), a cap on simultaneous handler threads, `429`/`503`
  with `Retry-After` for excess, and a sync client that waits out
  pacing with bounded retries. Loopback is exempt by default —
  behind a same-machine reverse proxy every remote client looks
  like loopback, so use `serve --rate-limit-loopback` there.
  Limits bound request rate, not a day's total transfer, and a
  flood can spend the global budget and starve honest peers until
  it stops; an observer can still see what a node holds and
  fetches over direct plain HTTP (proxy sync above moves that
  observation point to the proxy network).
- **Discovery abuse.** Peer announcements are self-signed and
  expiring, replay cannot roll a peer back to a stale address, and
  syncing from known peers refuses non-public literal addresses by
  default so an announcement cannot probe a volunteer's local
  network. But announcements are cheap to mint (Sybil shelves can
  flood peer lists up to the known-peer cap), a public hostname that
  resolves to a private address is not detected (multicast and
  unspecified literals are refused as non-public), and announcing
  publishes where a shelf lives — use the separate node key, and do
  not announce if being findable is itself the risk. Directory
  files get the same treatment as bundles (size cap, publisher
  signature or the whole file is refused, each entry verified and
  fresh, importing dials nothing), but a publisher whose judgement
  you import can still fill your peer list with Sybil shelves up to
  the cap, and exporting a directory that includes your own
  announcement links your curator key to your shelf's address —
  which is why export excludes it unless you ask.
- **Port mapping exposure.** `map-port` (UPnP) is an explicit
  operator action that publishes the shelf's sync port to the
  internet for a bounded lease; nothing maps a port on its own,
  permanent leases and privileged ports are refused, and an
  already-mapped port is reported, never stolen. But UPnP itself
  is unauthenticated: any device on the LAN can ask the router to
  open ports, with or without CypherLibrary, and a hostile LAN
  device can race the real gateway's SSDP reply (replies are
  believed only from the address they claim, on literal LAN
  space, with capped, DTD-free parsing — that bounds the damage
  to the LAN, it does not authenticate the router). While a
  mapping lasts, anyone can reach the sync port and learn the
  catalog and fetch pinned works — that is what being a reachable
  shelf means; do not map a port for a shelf whose holdings must
  stay unlisted, and disable UPnP on the router (forwarding by
  hand instead) if LAN devices opening ports is not acceptable.
- **Reader exposure.** The local reader serves full held works, not
  just the catalog. It binds loopback by default and refuses
  non-loopback `Host` headers there (DNS-rebinding guard), escapes
  untrusted catalog metadata, and downloads are attachments with
  `nosniff`, so a hostile record or a disguised-HTML work does not
  execute in the reader's origin. But binding it beyond loopback
  (`read --host 0.0.0.0`) publishes the shelf to the network with no
  authentication — that is the operator's explicit choice, and
  `serve` is the peer-facing surface. Reading progress/bookmarks
  stay in a local `reading.json` — never synced or bundled, so a
  peer learns nothing about what the operator reads — and saving
  progress requires a per-process form token, since any website can
  post a form to 127.0.0.1 even though it cannot read the shelf.
- **Full-text search over hostile works.** Searching inside held
  works parses every held TXT/MD/EPUB/PDF, so it reuses the
  reader's bounded text extraction (caps on chapters, pages,
  decompression, and extracted text), adds its own scan caps
  (works, per-work size, total extracted characters) and reports
  when it stopped early, and never fetches a catalog-only work to
  search it. Snippets are single printable lines — terminal escapes
  stripped — and escaped in the reader, so a hostile book's words
  stay inert. Extracted text is cached in a local index
  (`fulltext_index.json`) so repeat searches do not re-parse every
  book; the cache is derived data only — never synced or bundled,
  bounded in works/characters/file size, corrupt or hostile entries
  dropped on load, consulted only for works still held whose bytes
  still verify, and dropped when a work leaves the shelf, so it is
  neither a shadow copy nor a way to attribute invented text to a
  work. What remains is cost: a first search over a shelf of large
  hostile books makes its owner wait, bounded by the caps, not
  hang.
- **Hostile catalog bundles.** A bundle file is untrusted input:
  import caps its size and section counts, verifies every record,
  collection, and announcement, keeps a manifest only when a
  verified record vouches for it, and ignores fields claiming to be
  keys, chunks, or pins — importing pins, fetches, and dials nothing.
  But a bundle can still carry many individually valid records from
  curators you have no reason to trust (the spam limit above), and
  its peer announcements say where shelves live, like any
  announcement. Import bundles from people whose judgement you mean
  to take, and read the import report's rejected count.
- **Hostile EPUB/PDF metadata.** `--use-epub-metadata` /
  `--use-pdf-metadata` parse a file that may come from anywhere,
  so they read only the container and package documents (EPUB) or
  the XMP packet and trailer-pointed Info dictionary (PDF), under
  size caps, refuse DTDs (entity-expansion attacks), refuse
  package paths that escape the archive, decompress no PDF
  stream, and extract nothing to disk. What they cannot do is
  make the book's claims true: a hostile file can state a false
  author or a "public domain" rights line, and the curator who
  signs the prefilled record vouches for it. Read the printed
  fields before signing.
- **Hostile EPUB content in the reader.** Opening an EPUB in place
  parses chapter markup from a stranger's shelf, so extraction
  recovers text only: scripts, styles, images, and links never
  reach the page (nothing external is loaded), extracted words are
  escaped like catalog metadata, chapter/byte/text caps bound
  decompression, spine hrefs may not escape the archive or point
  outside it, and entity declarations refuse that chapter while
  the rest of the book reads. What remains is the text itself: a
  hostile book can still *say* anything, and a chapter that is
  mostly images reads as almost nothing here — the verified
  download in a full reader app is the complete book.
- **Hostile PDF content in the reader.** Opening a PDF in place
  parses page content streams from a stranger's shelf, so
  extraction reads only text-showing operators: JavaScript,
  actions, annotations, links, and images never reach the page,
  shown strings are escaped like catalog metadata, and
  object/page/per-stream/total-decompressed/text caps bound
  decompression bombs (a capped page is noted, the rest reads).
  Encrypted PDFs are refused rather than guessed at. What remains
  is the text itself, plus honest gaps: a scanned PDF extracts to
  no text, subset fonts without a ToUnicode map may decode as
  noise, and text inside form XObjects is not followed — the
  verified download in a full reader app is the complete book.
- **Bulk import signing what you did not check.** `add-many` signs
  many records with one flag, so it is a dry run by default: the
  plan lists every title/license and every skip, a file's own
  stated rights win over a shared `--license`, symlinks and hidden
  entries are refused, counts/sizes are capped, and a file changed
  since the plan is refused at apply time. What it cannot do is
  judge the folder: `--apply` vouches for everything the plan
  listed, including false rights lines in the files themselves.
  Read the plan.
- **A hostile fetch list.** `fetch-list` takes a list someone else
  wrote and, with `--apply`, dials its URLs and signs what comes
  back. So the dry run dials nothing, fetching is HTTPS-only with
  loopback/private/local literal addresses refused (a shared list
  must not probe the curator's LAN), every redirect hop is
  re-checked with no HTTPS-to-HTTP downgrade, downloads are capped
  per work and in total, bytes must match the stated format and
  any `sha256` pin, and a work with rights stated nowhere is
  skipped. What remains: a DNS name resolving inside your network
  is not detected, the asserted license is the list curator's
  claim, and `--apply` still vouches for the plan you read. Only
  fetch lists from curators you trust.
- **Replication-health inflation.** `health` counts sources this
  shelf has seen serving verified chunks, keyed by address or name.
  One operator behind many addresses can inflate a work's count,
  and a source that served some chunks may not hold the whole work.
  Manifest claims are never counted and cannot refresh a stale
  served sighting, sightings expire after 30 days, and shelves never
  met are invisible — so read the number as "sources seen lately",
  a prompt to adopt orphans, not as proof of independent copies.
  Preservation pledges (`pledge add`) bind only the pledging shelf
  — local, unsigned, never gossiped — so a pledge is not evidence
  to anyone else that a copy exists; and because an active pledge
  overrides the pinning policy, pledging a hostile curator's
  follow ID would pin whatever that list names next, which is why
  the follow ID names the curator key and a bare series ID is
  refused.
- **Key loss and key theft.** Lose a curator key and the pseudonym is
  unrecoverable. Steal it and the thief publishes as that curator.
  Guard `curator.key` like a diary key.
- **Copyright and other law.** The protocol carries a rights field
  and lets each node choose what it hosts, but it does not decide what
  anyone may lawfully copy or distribute. Volunteers are responsible
  for what their shelf holds under the law that applies to them. The
  design goal is preservation without a central kill switch — it is
  not a legal opinion and not a shield.

## Design stance

Every limit above is stated in the open because a preservation tool
that overclaims will eventually be trusted with something irreplaceable
and fail silently. The honest promise is narrower and stronger: *no
single removal works, every copy can be verified, and keeping a work
alive is as simple as one volunteer deciding to.*
