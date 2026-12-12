# CypherLibrary Roadmap

Percentages measure distance to **v1.0 as complete software**
(redefined 2026-12-12): everything a volunteer needs to run a
shelf and a reader needs to read, built and tested. A *living
network* — many independent volunteers, an independent security
review, a starter commons preserved by enough shelves — is the
post-1.0 goal below; software alone cannot produce it, so it no
longer sets the percentage. Current estimate: **~56%** (seed,
adversarial ingest hardening, discovery with peer directory files,
reader with local progress/bookmarks, resumable multi-peer fetching,
catalog bundles, operator policy, EPUB/PDF metadata prefill, bulk
folder import, fetch lists, in-place EPUB/PDF text reading,
reachability diagnosis, UPnP port mapping, replication health,
curator blocklist with shared signed lists, serving rate limits, full-text search, faceted
catalog search, curator key revocation/rotation, signed
collection updates, preservation pledges, SOCKS5 proxy sync and a persistent full-text index).

## v0.1 — The seed (done; ~20% of the way to software v1.0)

- [x] Manifesto, protocol spec, and threat model with honest limits.
- [x] Python reference library: content-addressed works (`cl1-<sha256>`),
  chunking with Merkle-root manifests, tamper rejection.
- [x] Ed25519 curator identities, signed catalog records with full
  bibliographic metadata (title/author/year/language/edition/ISBN/DOI/
  license/provenance/tags), signed collections, edition linking.
- [x] Volunteer node with pinning policy, on-disk persistence, gossip
  sync in-process and over HTTP, local accent-insensitive search.
- [x] CLI (add/search/get/list/stats/sync/serve), node runner, and an
  end-to-end demo proving origin-offline survival and forgery refusal.
- [x] 49 pytest tests, all passing (32 original + 17 adversarial ingest tests).
- [x] Adversarial self-review of ingest (2026-12-11): manifest poisoning, type confusion, unbounded fields, sync crashes, and disk exhaustion reproduced and fixed; see `docs/ADVERSARIAL_REVIEW.md`.

Why only ~20%: the seed proves the mechanism, but nobody can yet
*find* peers without being handed a URL, read comfortably, or trust
that a work they care about has enough copies. Those are the product.

## v0.2 — Find each other, read comfortably (~47%)

- [x] Peer discovery without a central registry (first slice,
  2026-12-11): signed, expiring peer announcements gossiped between
  shelves (`/peers`), signed peer directories any node may publish
  and any reader may choose, and `announce`/`peers`/`sync-known`
  CLI so known peers actually get used. Directory import/export in
  the CLI done (2026-12-12): `export-directory` publishes the fresh
  announcements a node knows as one signed file
  (`cypherlibrary-peer-directory/1`, signed by the curator key; the
  operator's own announcement is excluded unless `--include-own`,
  so publishing does not link the curator identity to the shelf's
  address) and `import-directory` learns from such a file as
  hostile input — size cap before parsing, publisher signature or
  the whole file is refused, future-dated directories refused,
  each entry verified under its own key and counted
  learned/already-known/rejected/expired/duplicate, nothing dialed.
  Still missing: traversal beyond one home router (below) and
  real volunteers announcing —
  proven between test nodes, not a living network.
  Reachability diagnosis done (2026-12-12), the first NAT slice:
  `check-address <url>` classifies an address without dialing it
  (loopback / private LAN / carrier-grade NAT shared space, where
  home port forwarding cannot help / link-local / reserved incl.
  multicast / local hostname / public literal / DNS name) and
  probes `GET /info` at exactly the address the operator typed —
  redirects refused, response capped, a non-shelf answer reported
  as such. `announce` warns when the address is one `sync-known`
  skips by default, and `serve` bound to loopback says only this
  machine can sync from it. Multicast no longer counts as a public
  peer address (the standard library reports it `is_global`).
  Port mapping done (2026-12-12), the first traversal slice:
  `map-port` explicitly asks the home router (UPnP IGD, SSDP
  discovery or `--description-url`) to forward the shelf's TCP port
  for a bounded lease (1 minute–24 hours, never permanent,
  unprivileged ports only) and prints the address to announce;
  `unmap-port` removes it. Nothing maps a port on its own — not
  `serve`, not `announce`. An already-mapped external port is
  reported (UPnP 718) and left untouched, never stolen. Gateway
  answers are hostile input: an SSDP reply is believed only when
  its LOCATION is literal LAN space and is the address that
  answered, description/SOAP bodies are capped, redirects and
  DTDs refused, the control URL must stay on the gateway's host.
  When the gateway's external address is itself carrier-grade NAT
  or private (double NAT), the result warns instead of claiming
  the shelf is reachable. Still missing: hole punching, relays,
  NAT-PMP/PCP — one home router is traversed, carrier-grade NAT
  still wins; and a probe from the same LAN cannot prove the
  internet path (hairpin), so the honest check is from another
  network.
- [~] A reader: browse/search the local catalog, follow curators and
  collections, open TXT/MD in place, hand PDF/EPUB to local readers,
  offline shelf of pinned works. First slice done (2026-12-12): local
  web reader (`read` CLI, loopback by default, DNS-rebinding guard,
  untrusted metadata escaped) with shelf/search/work/collection/
  curator pages, TXT/MD in place, verified downloads, and honest
  catalog-only state. Reading progress/bookmarks done (2026-12-12):
  want/reading/finished, percent, and a bookmark note per work,
  persisted locally in `reading.json`, shown as "Continue reading",
  never signed or synced; the one state-changing route requires a
  per-process form token so other websites cannot post progress to
  the loopback reader. In-place EPUB reading done (2026-12-12):
  chapters extracted in spine order as plain text (`epub_text`) —
  markup parsed only to recover its words, so no scripts, images,
  links, or layout reach the page; per-chapter/total byte and text
  caps, hrefs may not escape the archive, entity declarations
  refused per chapter (a plain DOCTYPE is stripped), one bad
  chapter skipped with a note while the rest reads, HTML chapters
  fall back to a text-only parse, and an EPUB-claimed work whose
  bytes are not an EPUB says so and offers the download instead of
  rendering whatever it is. In-place PDF reading done
  (2026-12-12): the text pages show, in page-tree order, decoded
  through each font's ToUnicode map when present (`pdf_text`) —
  only text-showing operators are read, so no actions, annotations,
  links, images, or layout reach the page; object/page/stream/text
  caps bound decompression, pages in compressed object streams are
  read, one bad page is noted while the rest reads, encrypted PDFs
  are refused, and a scanned PDF honestly extracts to no text.
  Still missing: EPUB/PDF layout/images, an installable app a
  non-technical person uses.
- [x] Resumable, chunk-level fetching from multiple peers
  (2026-12-12): a work no peer completes stays *pending* — verified
  chunks and manifest kept under their own caps, never pinned or
  served as held — and the next sync, from any peer, fetches only the
  missing chunks, across restarts too. `sync_from_many` /
  `sync_from_urls` (CLI `sync <url> [<url> ...]`) fetch each chunk
  from whichever peer has it in one round, routing around a peer
  that withholds or corrupts a chunk; competing manifests are tried
  until one assembles into the work ID, and a pending manifest that
  proves to be poisoning is discarded with its garbage. Still
  missing: parallel (concurrent) chunk requests — fetching is
  sequential per chunk — and rarest-first scheduling.
- [x] Catalog import/export (2026-12-12). First slice done (2026-12-12): catalog
  bundles (`export-catalog`/`import-catalog`, format
  `cypherlibrary-catalog-bundle/1`) move signed records, collections,
  vouched manifests, and fresh peer announcements by file — bootstrap
  without a live peer, backup, starter-collection handoff. No work
  bytes, no keys; import is hostile-input ingest (size/count caps,
  per-entry signature verification, manifest kept only when a
  verified record vouches for it, as *pending* catalog-only state)
  and pins, fetches, and dials nothing. EPUB metadata prefill done
  (2026-12-12): `add book.epub --use-epub-metadata` reads Dublin
  Core fields from the package document (explicit options win;
  DTDs, oversized XML, and package paths escaping the archive are
  refused; rights copied verbatim for the curator to check). PDF
  metadata prefill done (2026-12-12): `add book.pdf
  --use-pdf-metadata` reads XMP Dublin Core first and the Info
  dictionary the trailer points to for gaps (so outline/bookmark
  titles are never mistaken for the work's), decompresses no
  stream, and never maps the file's creation date or producing
  software onto the work's year or author. Bulk folder import
  done (2026-12-12): `add-many <folder>` plans EPUB/PDF/TXT/MD
  works already on the curator's disk — dry run by default listing
  titles/licenses and every skip with its reason, signing/pinning
  only with `--apply`; EPUB/PDF fields from each file's metadata
  (no title stated = skipped, never guessed), TXT/MD titled from
  the filename and labelled as such, shared license/language fill
  gaps only so a file's own rights win, symlinks/hidden/duplicates
  refused, count/size caps, a file changed since the plan is
  refused at apply time, re-running is idempotent. Fetch lists
  done (2026-12-12): `fetch-list <list.json>` builds a starter
  shelf from works already in an existing public-domain/open-access
  collection — a curator-supplied list of URLs with asserted
  title/author/license/provenance and an optional `sha256`/`size`
  pin of the exact bytes. The dry run dials and signs nothing;
  `--apply` fetches HTTPS-only (loopback/private/local literal
  addresses refused unless `--allow-private`, each redirect hop
  re-checked, no HTTPS→HTTP downgrade), streams under per-work and
  total caps, requires the bytes to match the stated format
  (EPUB parses, PDF header, TXT/MD is UTF-8) and any pin, fills
  gaps from file metadata while reporting title/rights mismatches,
  and skips a work whose rights are stated nowhere (entry, shared
  `--license`, or file). Provenance defaults to the source URL with
  the query stripped. Honest limit: no built-in catalogue of any
  collection — the curator supplies the list — and a DNS name
  resolving to a private address is not detected (same limit as
  peer announcements), so lists are only as trustworthy as their
  curator.
- [x] Node operator guide and control (2026-12-12): a persisted
  pinning policy (`policy set` by language/tag/format/curator/
  collection/per-work size) that sync obeys across restarts,
  `--max-storage-mb` disk budget in the CLI, `unpin` that prunes
  chunks (shared chunks stay), keeps the catalog record, and is
  remembered so the next sync does not re-pin it, plus
  `docs/OPERATOR.md`. A corrupt policy file fails closed instead of
  reverting to pin-everything. Honest limit: language/tag/format
  are curator-asserted, so only curator/collection filters resist
  a spammer relabelling spam.

## v0.3 — Harden and widen (~80%)

- [~] Anonymity transport option for nodes and readers; encrypted
  peer links by default. First slice done (2026-12-12): outgoing
  sync through a SOCKS5 proxy (`sync --proxy socks5://host:port`,
  `sync-known --proxy ...`, library `proxy=` on the sync calls) —
  the interface an anonymity network's local client offers.
  Hostnames travel to the proxy as names and are resolved there,
  never locally, so `.onion` shelf addresses are reachable and peer
  names stay out of local DNS; catalog, chunks, peer gossip and
  redirects all stay inside the proxy; environment proxy variables
  are explicitly disabled so they cannot reroute the traffic; and
  a dead, refusing, or authentication-demanding proxy fails closed
  — nothing falls back to dialing the peer directly. Only the
  no-authentication method is offered (credentials in the proxy
  address are refused), and the port must be stated. Serving side:
  a shelf served on loopback behind an anonymity network's
  forwarding can be announced by its `.onion` address today (see
  OPERATOR.md); nothing built-in manages that forwarding. Still
  missing: encrypted peer links by default, proxy support in
  `fetch-list`/`check-address`, and any anonymity guarantee beyond
  what the proxy network itself provides — plain HTTP through a
  proxy is readable at its exit unless the address is `.onion` or
  HTTPS.
- [~] Full-text search over locally held works; richer catalog search
  (facets, year ranges, language filters). First slice done
  (2026-12-12): `search --full-text` and the reader's "inside held
  works" box search the words inside held TXT/MD/EPUB/PDF works —
  EPUB/PDF through the same bounded plain-text extraction as
  in-place reading, every query token required, accent-insensitive,
  snippet plus chapter/page location, ranked by matching words.
  Catalog-only works are never fetched to search them; a work whose
  bytes do not parse as their claimed format or fail verification is
  skipped and counted; snippets are single printable lines, escaped
  in the reader. The scan is bounded (500 works, 64 MiB per work,
  20M characters) and says when it stopped early; scanned PDFs have
  no text to find. Faceted catalog search done (2026-12-12):
  `search --language/--format/--tag/--author/--year-from/--year-to/
  --curator/--held-only` and the reader's filter fields narrow the
  ranked results (any value within a facet, every facet across;
  tag/author accent-insensitive, curator by full key or 8+ hex
  prefix, held-only answered by the node from its own chunks);
  filters alone browse that slice, a work with no stated year
  matches no year range, and malformed filters are reported as
  errors instead of looking like an empty library. Honest limit:
  facet fields are curator-asserted claims — only the curator key
  is proven by the signature. Persistent full-text index done
  (2026-12-12): extracted segments are cached in
  `fulltext_index.json` beside the node's state (2,000 works / 20M
  characters, oldest evicted, 64 MiB file cap on load) so repeat
  searches do not re-parse every EPUB/PDF. It is derived data only —
  never signed, synced, gossiped, or bundled; deleting it loses only
  speed; a corrupt or hostile file loads empty or drops bad entries
  one by one; an entry is used only for a work still held whose
  bytes still verify (a tampered chunk is skipped and its entry
  dropped), and unpinning or losing a work drops its extracted text
  with the bytes, so the index never becomes a shadow copy. Honest
  limit: it is a bounded extracted-text cache, not an inverted
  index, and the per-search scan caps still apply.
- [~] Replication health: how many independent nodes hold each work,
  "adopt an orphan" prompts for works with few copies, preservation
  pledges per collection. First slice done (2026-12-12): sync records
  sightings of other shelves in `holdings.json` — *served* (seen
  serving hash-verified chunks, counted) kept apart from *claimed*
  (offered a manifest, reported but never counted, and a fresh claim
  cannot refresh a stale served sighting); sightings expire after 30
  days and attach only to works known from a verified record, under
  work/holder/label caps. `health [--min-copies N] [--all]` lists
  orphans (no known copy anywhere) and at-risk works fewest-first
  with adopt/keep-pinning prompts. Honest limit: counts are sources
  this shelf has seen (by address/name), not proven independent
  nodes — one operator behind many addresses inflates them, partial
  sources count as sources not full copies, and shelves never met
  are invisible. Preservation pledges done
  (2026-12-12): `pledge add <follow-id> [--until YYYY-MM-DD]`
  commits this shelf to keep a collection's works — while active,
  sync pins them over the pinning policy and an earlier `unpin`
  (follow ID tracks the curator's updates, version ID keeps that
  version only, a bare series ID is refused because it does not
  name whose list it is), `unpin` refuses pledged works until the
  pledge is removed or expires, expired pledges stop binding but
  stay listed, and `pledge list`/`health` report keeping /
  incomplete (missing works named) / unknown / forked / expired
  with the fewest known copies among the listed works. Persisted
  fail-closed in `pledges.json`. Honest limit: local and unsigned
  — not gossiped, proof to nobody; disk budget, blocklist, and key
  revocation still apply. Still missing: any way to see holders
  beyond sync partners.
- [~] Spam resistance: local curator trust lists, record filtering,
  rate limits for sync peers. First slice done (2026-12-12): a local
  curator blocklist (`trust block <key>`, persisted fail-closed in
  `trust.json`) — a blocked curator's records and collections are
  refused at sync (counted rejected, never wanted for fetching or
  pinning) and at catalog-bundle import (their manifests lose their
  voucher), blocking purges what is already held and drops pending
  partials no remaining record vouches for, and `search`/the reader
  show the full key to block while blocking your own key is
  refused. Works already pinned stay pinned. Rate limits for
  sync peers done (2026-12-12): a served shelf paces each client
  IP and all clients together with token buckets — catalog-shaped
  requests (`/catalog`, `/peers`, `/info`, unknown paths) on a
  small budget (burst 20, one per two seconds per client), chunks
  on a generous one (burst 300, 30/second), global ceilings so
  address rotation cannot multiply the load, a bounded client
  table, and a cap of 32 simultaneous handler threads; excess
  gets `429` (or `503` when full) with `Retry-After`, and this
  library's sync client waits out the pacing with bounded
  retries and capped waits, so an honest sync completes and a
  hostile peer cannot stall it with long demanded sleeps.
  Loopback is exempt by default (`serve --rate-limit-loopback`
  when a same-machine reverse proxy makes remote clients look
  local; `--no-rate-limit` for a trusted LAN). Shared signed
  blocklists done (2026-12-12): `trust export <file>` publishes
  the shelf's list as a signed file
  (`cypherlibrary-blocklist/1`); `trust import <file>` previews
  another operator's list — publisher, entry count, how many are
  new here — and blocks nothing until `--apply`, which purges as
  `trust block` does but always skips the importer's own key and
  the publisher's. Import is hostile-input ingest (2 MiB cap
  before parsing, strict fields, full 64-hex unique keys,
  future-dated refused, publisher signature or the whole file is
  refused). Honest limit: per-key for the blocklist — a spammer
  can mint a new key — and the signature proves who published a
  list, not that its entries deserve blocking, so adoption is a
  previewed operator choice and nothing auto-applies, gossips, or
  updates itself; rate limits bound request rate, not a day's
  total. Still missing reputation.
- [x] Curator key revocation and rotation (2026-12-12): a signed
  key statement (`key revoke [--successor <key>]` / `key rotate
  <successor-key>`, persisted fail-closed in `key_statements.json`)
  gossips on sync and in catalog bundles and is applied before the
  records travelling with it. Revocation is terminal (no later
  statement un-revokes), purges and refuses everything the key
  signed, and may name a successor; rotation keeps material dated
  up to the statement and refuses/purges later-dated material;
  future-dated and stale statements are refused, stored statements
  are capped but a statement about a curator the shelf holds
  material from is never crowded out, signing with a dead key is
  refused (`add`/`add-many`/`fetch-list`), and the reader's
  curator page shows the statement and successor. Honest limit:
  whoever holds the key can sign a statement (owner or thief; first
  to arrive wins), record dates are signer-asserted so rotation
  does not stop backdated junk — revocation is the compromise tool
  — and there is no pre-committed successor/recovery key yet.
- [x] Signed collection updates (2026-12-12): a collection is a
  series (`cl1ser-...`, scoped by the curator key) of signed
  versions, each naming the version it replaces (`previous`).
  `collection publish` signs version 1, `collection update
  <series> --add/--remove` signs the next version on top of the
  current one (even when addressed by a stale version's ID, so an
  update cannot fork by accident), and only the signing key can
  update. Shelves keep every version as history; the reader and
  `collection list` show the current version, older versions say
  so and link forward, and replaying an old version never rolls a
  list back. Followers pin the follow ID
  (`cl1ser-...@<curator-key>`) in the pinning policy and receive
  updates on sync; the key in the follow ID means a series string
  copied by another key selects nothing for them, while a version
  ID (`cl1col-...`) pins that version only. Collections signed
  before versioning still verify (their payload omits the new
  fields) and can be succeeded by a series whose version 1 names
  them. Two different signed collections at the same highest
  version are a fork: flagged in the reader and CLI, neither
  counts as current, series-followers pin nothing from it, and
  updating is refused until the curator publishes a new series.
  Honest limit: a stolen key can sign a hostile update or a fork
  until revocation reaches the shelf, and a version whose
  predecessor was never seen is accepted on its signature alone
  (history may have gaps; the newest signed version still wins).

## v1.0 — Complete software (100%)

Everything below is buildable and testable without waiting for
adoption. When all of it is done, the software is complete —
whether the world uses it is the next goal, not this one.

- [ ] All of v0.2 and v0.3 above.
- [ ] A reader a non-technical person can install and use to find,
  read, and preserve works (installable app, reading progress,
  bookmarks, in-place PDF/EPUB).
- [ ] Documented, tested behaviour for the bad days: hostile peers,
  poisoned catalogs, mass node loss, key compromise.
- [ ] Starter-commons tooling: import and curate a public-domain /
  open-license starter collection with provenance, ready for
  shelves to pin (the collection existing is software; enough
  shelves preserving it is adoption).
- [ ] A security-review package: protocol spec, threat model, and
  adversarial tests packaged so an independent reviewer can audit
  without reverse-engineering intent. (The independent review
  itself is post-1.0: only someone else can do it.)

## Post-1.0 — A living library

The original v1.0 definition, kept as the goal after the software
is complete. No date is promised for this: it depends on people,
not code.

- [ ] Many independent volunteer nodes across jurisdictions, syncing
  without any of them being load-bearing.
- [ ] Independent security review of the protocol and reference code.
- [ ] A starter commons preserved by enough shelves that losing any
  ten changes nothing.
