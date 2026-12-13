# CypherLibrary (LIV) — The Uncensorable Library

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

**Call it LIV.** CypherLibrary is the full name; LIV is the name for
everyday use — three letters, one syllable, easy to say in English and
Portuguese. It comes from *library*, and it echoes *livro* (Portuguese
for book) and *live*: a library that stays alive because its copies
live on volunteers' shelves, not in one building. Short names stick,
and this one is meant to pass easily from person to person — which is
how shelves spread. A planned sister project for audio, CypherAudio,
will go by VOX: LIV keeps, VOX speaks.

- 📜 **[Read the Manifesto](docs/MANIFESTO.md)** — why this exists.
- 📐 **[Protocol Spec](docs/SPEC.md)** — works, chunks, catalog, collections, sync.
- 🕶️ **[Threat Model](docs/THREAT_MODEL.md)** — what this resists, and honest limits.
- 🔎 **[Security Review Package](docs/SECURITY_REVIEW.md)** — invariants, where each is tested, and how to reproduce the checks (including the parser fuzzer). Not an independent review; that is still to come.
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

# or install the `cypherlibrary` command itself (still needs Python
# 3.10+; there is no signed installer or package-index release yet —
# releases are reproducible source archives, see docs/RELEASE.md):
.venv/bin/pip install .
.venv/bin/cypherlibrary --version
.venv/bin/cypherlibrary --data ./shelf read --open   # reader, opened for you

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
#    then open http://127.0.0.1:8789 — browse, search, open TXT/MD and
#    EPUB/PDF (extracted plain text + raster images) in place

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
| Signed catalog records (full bibliographic metadata, rights, provenance) and signed curator collections | Rendering PDF/EPUB layout in place — both open as extracted plain text with their raster images (below); no layout, EPUB links jump only between the book's own chapters, and PDF links/outline jump only between the book's own pages |
| Volunteer nodes with pinning policy, on-disk persistence, gossip sync in-process and over HTTP | Hole punching or relays (port mapping below is the first traversal slice; sync through a SOCKS5 proxy is below) |
| Local search over the replicated catalog (title/author/tags/metadata, accent-insensitive), narrowed by facet filters (`search --language/--format/--tag/--author/--year-from/--year-to/--curator/--held-only`, or the reader's filter fields; filters alone browse that slice, a work with no stated year is never guessed into a year range, and malformed filters are errors, not empty results), plus full-text search inside held TXT/MD/EPUB/PDF works (`search --full-text`, or the reader's "inside held works" box): every token must match, accent-insensitive, snippet with chapter/page location, bounded scan that reports when it stopped early, with extracted text cached in a persistent local index (`fulltext_index.json`, derived data only: never synced or bundled, dropped when a work leaves the shelf, deleting it loses only speed); catalog-only works are never fetched to search them | Facet fields are curator-asserted claims (only the curator key is the signature's own), the index is a bounded cache (2,000 works / 20M characters, oldest evicted) rather than an inverted index over the whole catalog, and scanned PDFs have no text to find |
| Edition linking, deduplication by hash, CLI (add/search/get/list/stats/sync/serve) | Replication incentives, storage proofs, or a public network |
| Hostile-peer ingest hardening: structural validation, staged verified assembly before pinning, size caps, optional disk budget ([adversarial review](docs/ADVERSARIAL_REVIEW.md)) | Spam filtering beyond ingest caps, the local curator blocklist, the serving rate limits and local peer reputation below; shared signed blocklists below are adopted only by previewed choice, and reputation is never shared at all |
| Peer discovery without a central registry: signed, expiring peer announcements gossiped between shelves, signed peer directories readers choose, `announce`/`peers`/`sync-known` CLI, and directory files (`export-directory`/`import-directory`) a volunteer can hand to another — publisher signature and every entry verified, importing dials nothing, and your own announcement is left out of your published directory unless you ask, so it does not link your curator key to your shelf's address | A public network or volunteers yet — discovery is proven between test nodes, not a living network |
| A local reader: browse/search your shelf in a browser, collections and curator pages, TXT/MD in place, EPUB in place as plain text extracted in spine order — headings, lists, quotations, and tables (rows, header and plain cells, empty cells keeping their column, merged cells keeping their bounded colspan/rowspan) emphasis and raised/lowered runs (``<em>``/``<i>``, ``<strong>``/``<b>``, and ``<sub>``/``<sup>`` for footnote markers and formulas, nested included, around and inside links and table cells, reduced to the four allowlisted words ``em``/``strong``/``sub``/``sup`` and rebuilt around escaped text; a marker raised by CSS ``vertical-align: super``/``sub`` — inline or as a stylesheet class, under the browser cascade, ``baseline`` putting it back on the line — keeps its position the same way, while lengths, percentages, and table-cell values are not read; emphasis stated by CSS ``font-style: italic``/``font-weight: bold`` — inline or as a stylesheet class, under the same cascade, ``normal`` switching it off over a tag or inheritance, ``lighter``/an ``oblique`` angle/a variable-font weight not read — keeps its emphasis the same way), ordered lists keeping their numbers (``ol start``/``li value``/``reversed`` counted at extraction, nested lists separate, only a bounded integer rendered; the marker style — letters, roman numerals, a bullet shape, or none, from the ``type`` attribute or CSS ``list-style-type`` inline/stylesheet under the browser cascade — survives as one allowlisted word, an item's own stated style winning over its list's), definition lists keeping their term/definition pairing (``dt``/``dd`` grouped into one list, unclosed terms closing as browsers read them; only the allowlisted kinds rendered), and stated text alignment (inline ``text-align``/``align`` or a linked/embedded stylesheet's element/class/id rules under the browser cascade, one of four allowlisted words; sheets load only from inside the archive, bounded) keeping the book's own structure — with the images each chapter embeds shown where the chapter places them in reading order, a contents list, and the book's internal links (footnotes, cross-references) jumping between chapters (markup parsed only to recover its words, image references, and link targets: no scripts or layout, and a link pointing outside the book or outside its reading order is plain text, never clickable; an image must resolve inside the archive and not be contradicted by the manifest before it is served — raster types matching their claimed type by magic bytes, SVG — a member or drawn inline in a chapter — only as a sanitized rebuild (script, event handlers, foreign content, animation, and external references stripped) — under count/size caps; bad chapters skipped with a note, entity declarations refused), PDF in place as the text its pages show plus the raster images each page paints (image XObjects and inline `BI`/`ID`/`EI` images alike), in page-tree order and decoded through each font's ToUnicode map, with the document outline as a contents list and link annotations that jump inside the book listed by target page (only text-showing and image-painting operators are read from content streams; a link or bookmark is clickable only when its destination — explicit array, GoTo action, or named destination — resolves to a page of the book's own page tree, and a URI/Launch/RemoteGoTo/JavaScript action is dropped with its target, never clickable and never kept; outline titles are escaped; decompression capped, bad pages noted, a scanned PDF reads as its page images; JPEG streams served as they are after their magic bytes agree, raw/Flate/LZW samples — gray/RGB/CMYK/indexed, predictors undone, an SMask kept as alpha — re-encoded as PNG under count/dimension/pixel/size caps, unsupported codecs not listed), verified PDF/EPUB download, reading progress/bookmarks kept only on your machine (never synced; saving is form-token guarded), loopback-only by default with a DNS-rebinding guard, untrusted catalog metadata escaped | In-place PDF/EPUB layout (EPUB tables keep their rows, cells, and bounded colspan/rowspan but not CSS beyond stated text alignment (only simple selectors and the ``text-align``/``vertical-align``/``list-style-type``/``font-style``/``font-weight`` properties are read from a book's stylesheets; at-rules, combinators, and other properties are not), a nested table flattens into the cell holding it, and an image inside a cell follows its row; EPUB images show where the chapter places them in reading order, not CSS layout or positioning; PDF raster images show where the page paints them in content-stream order, which is drawing order, not visual position, and PDF links are listed by target page — an annotation carries no text and no rectangle is recovered — with jumps landing on the page, not an exact spot; PDF JPEG 2000/JBIG2/CCITT images are not decoded), an installable app, or fetching a catalog-only work on click — syncing stays an explicit operator action |
| Resumable multi-peer fetching: works no peer completes stay pending (verified chunks kept under caps, never served as held) and resume from any peer fetching only missing chunks; `sync` takes several peer URLs at once, and chunk requests pipeline up to eight at a time per work, with first choice spread across the shelves offering it by rank weight and measured speed (the best-known shelf is asked most often, never exclusively; a shelf measured slower at serving verified chunks in this sync is asked proportionally less, down to a bounded floor, and requests still in flight count against it, so it never collects a queue before its first sample lands; fallbacks stay in reputation order, corrupt offers counted and routed around), so a large book neither pays a full round trip per chunk nor hammers one volunteer; works are fetched rarest-first (pledged first, then fewest sources seen serving verified chunks), so a peer's catalog order cannot fill the disk budget with common works before the rare one is safe, and chunks within a work are fetched rarest-first too, from the per-chunk availability each peer states in its catalog (a bitmap per manifest): the chunk only one shelf claims is asked for before chunks every shelf claims, claiming shelves are asked before shelves stating they lack a chunk, and a lying statement changes only the order — every source stays a fallback and every byte is hash-verified | Speed is measured only within one sync and only from verified chunks, so a shelf slow at the start is re-probed at a bounded floor rather than remembered as slow; availability is a claim a peer can lie about either way |
| Catalog bundles: `export-catalog`/`import-catalog` move records, collections, manifests, and fresh peer announcements by file (bootstrap, backup, starter-collection handoff) — no work bytes, no keys; import verifies entry by entry and pins/fetches/dials nothing. Bulk import: `add-many <folder>` plans a folder of EPUB/PDF/TXT/MD works (dry run first: titles/licenses listed, skips explained, symlinks/hidden/duplicates refused) and signs/pins only with `--apply`; a file's own stated rights win over a shared `--license`. Fetch lists: `fetch-list <list.json>` builds a starter shelf from works already in an existing public-domain/open-access collection — a curator's list of URLs with asserted title/author/license (and an optional `sha256` pin of the exact bytes); the dry run dials and signs nothing, `--apply` fetches HTTPS-only (private/LAN addresses and HTTPS→HTTP redirects refused), streams under caps, checks the bytes match the stated format and pin, and skips any work whose rights are stated nowhere | A built-in catalogue of collections — the curator supplies the list, and a DNS name that resolves inside your network is not detected, so only fetch lists from curators you trust |
| Operator control: a persisted pinning policy (`policy set --language/--tag/--format/--curator/--collection/--max-work-mb`) sync obeys, `--max-storage-mb` disk budget in the CLI, `unpin` that prunes chunks and is not undone by the next sync, and an [operator guide](docs/OPERATOR.md) | A policy that can judge content — language/tag/format are curator-asserted, so only curator/collection filters cannot be faked by a spammer |
| EPUB/PDF metadata prefill: `add book.epub --use-epub-metadata` / `add book.pdf --use-pdf-metadata` read the book's own fields (Dublin Core; PDF XMP first, Info dictionary filling gaps) into the record you sign; explicit options win, hostile files (DTD/entity expansion, oversized metadata, escaping package paths) are refused, and a PDF's file-creation date and producing software are never dressed up as the work's year or author | Trusting the book's own claims — extracted rights/metadata are copied verbatim for the curator to check before signing, not verified facts |
| Reachability diagnosis and port mapping: `check-address <url>` classifies an address (loopback/private LAN/carrier-grade NAT/public/DNS) and probes its `/info` — dialing only the address you type, redirects refused, response capped — `announce` warns before you publish an address peers cannot use, and `map-port` explicitly asks the home router (UPnP, NAT-PMP with `--protocol nat-pmp`, or PCP with `--protocol pcp`, for routers that offer those instead) to forward the shelf's port for a bounded lease (1 minute–24 hours, never permanent, unprivileged ports only, an already-mapped port is reported never stolen) and prints the address to announce; `unmap-port` removes it. Gateway answers are treated as hostile: SSDP replies are believed only from the address they claim, descriptions/SOAP are capped, DTDs and off-host control URLs refused; NAT-PMP and PCP replies are believed only from the gateway's own address and port, echoing the port asked about (PCP also the mapping nonce, which is recorded owner-only in the data directory so `unmap-port --protocol pcp` can name the mapping, and printed for `--nonce` recovery), and a granted port/lease different from the request is reported as granted (an overlong lease or privileged port is deleted again and refused) | Traversal beyond one home router — carrier-grade NAT and double NAT still defeat it (the result warns instead of claiming success), and there is no hole punching or relay yet; UPnP, NAT-PMP, and PCP are all unauthenticated, so any LAN device can ask the router to open ports — disable UPnP and forward by hand if that is not acceptable. A check from your own LAN cannot prove the internet path (hairpin limits), so check from another network |
| Replication health: `health` lists works with the fewest known copies first (orphans and at-risk, with an adopt/keep-pinning prompt), counting this shelf plus sources seen serving verified chunks in the last 30 days during sync; a shelf that only lists a manifest is reported as claiming, never counted, and a fresh claim cannot refresh a stale served sighting; signed holder statements (`holders publish`, explicit opt-in, relayed by gossip and bundles) add claimed holders from shelves never met, also never counted | A guarantee — counts are sources this shelf has seen serving, not proven independent nodes; one operator behind many addresses inflates them, claims prove only who claimed, and a shelf that never publishes stays invisible beyond its sync partners |
| Curator blocklist: `trust block <curator-key>` refuses a known spammer's records and collections at sync and bundle import, purges the ones already held (search and the reader stop showing them; this shelf stops re-serving them), and drops pending partials nobody else vouches for; persisted in `trust.json`, a corrupt file stops the node instead of silently unblocking. `search` and the reader's curator page show the key to block, and blocking your own key is refused. `trust export <file>` publishes your list as a signed file (`cypherlibrary-blocklist/1`); `trust import <file>` previews another operator's list (publisher, how many keys are new) and blocks nothing until `--apply`, and even then your own key and the publisher's are skipped | A spam cure — adoption is your choice because the signature proves who published a list, not that its entries deserve blocking (a hostile list applied blindly would be a censorship tool); it blocks a key, not a person; a spammer can mint a new key, and works already pinned stay pinned until you `unpin` them |
| Serving rate limits: a reachable shelf paces each client IP and all clients together (catalog requests on a small budget, chunks on a generous one), answers excess with `429` + `Retry-After`, and caps simultaneous handler threads (`503` when full); this library's sync client waits out the pacing (bounded) so honest syncs still complete, and loopback is exempt unless `--rate-limit-loopback` (use behind a same-machine reverse proxy); `--no-rate-limit` disables it for a trusted LAN | A bandwidth guarantee — limits bound request rate, not a day's total, and a flood can still spend the global budget and starve honest peers until it stops |
| Curator key revocation and rotation: `key revoke [--successor <key>]` signs a statement with your own curator key that a leaked key is dead — it gossips on sync and travels in catalog bundles, and shelves that learn it refuse and purge everything that key signed (pinned bytes stay; other curators' records are untouched) without anyone typing a blocklist entry. `key rotate <successor-key>` is planned succession: material the old key already signed stays welcome, anything dated later is refused, and `add` refuses to sign with a dead key. Revocation is terminal — no later statement rotates a revoked key back to life — and the reader's curator page shows the revocation/rotation and successor | Proof of who signed it — whoever holds the key (owner or thief) can revoke or rotate it, and the first statement to reach a shelf wins; record dates are signer-asserted, so after a rotation a thief can backdate junk (revocation is the compromise tool), and a shelf that never syncs with one that learned the statement never learns it. No pre-committed successor or recovery key yet |
| Signed collection updates: `collection publish --name "..." <work-ids>` signs version 1 of a series and `collection update <series> --add/--remove <work-id>` signs the next version naming the one it replaces; shelves keep every version as history, the reader shows the current one (older versions say so and link forward), and replaying an old version can never roll a list back. Followers pin the follow ID (`cl1ser-...@<curator-key>`, from `collection list`) in `policy set --collection` and get updates on sync — the key is part of it, so a series string copied by another key cannot hijack followers; a version ID pins that version only. Collections signed before versioning still verify and can be succeeded. Two different signed versions claiming the same newest version are a fork: flagged, with neither shown or pinned as current | A way to resolve a fork in place — the curator publishes a new series; and a stolen key can sign a fork or a hostile update until it is revoked |
| Anonymity transport: `sync --proxy socks5://127.0.0.1:9050` (and `sync-known`, `fetch-list`, and `check-address` with `--proxy ...`) routes every connection through a local SOCKS5 proxy — the interface an anonymity network's client offers — instead of dialing peers directly. Hostnames are resolved by the proxy, never locally, so `.onion` shelf addresses work and peer names stay out of local DNS; redirects stay inside the proxy, environment proxy variables cannot reroute the traffic, and a dead or refusing proxy fails closed: nothing falls back to a direct connection that would reveal the address being hidden. Fetch-list downloads (redirects included, private-address refusal unchanged) and address probes take the same proxy, so a starter shelf can be built without telling every collection the curator's address and a `.onion` shelf can be checked. A shelf can likewise be served on loopback behind an anonymity network's forwarding and announced by its `.onion` address (see the operator guide) | Anonymity by itself — the proxy network's own properties decide that, and plain-HTTP sync through a proxy is still readable by the proxy's exit unless the peer address is `.onion` or HTTPS; only no-authentication proxies are supported, and plain-HTTP shelves remain possible (serving beyond loopback warns) |
| Preservation pledges: `pledge add <follow-id> [--until YYYY-MM-DD]` commits this shelf to keep a collection's works — while active, sync pins them even when the policy or an earlier `unpin` would refuse them (a follow ID tracks the curator's updates; a version ID keeps that version only), `unpin` refuses pledged works until the pledge is removed or expires, and `pledge list`/`health` say plainly whether each pledge is being kept (keeping / incomplete with missing works named / unknown / forked / expired). Persisted in `pledges.json`, fail-closed like the policy | Proof to anyone else — a pledge is local and unsigned, not gossiped; the disk budget, blocklist, and key revocation still apply, and a forked series selects nothing until its curator resolves it |
| Starter-commons packages: `commons build <collection> <file>` packages one curated collection for volunteers — its signed identity, every listed work with the license and provenance copied from its signed record (the build refuses when any work states neither, and never overwrites a file), totals to judge the disk cost, and a catalog bundle filtered to that collection alone (no work bytes, no keys, no peer addresses). `commons verify <file>` checks a package without touching your shelf — signatures, header against the signed collection, every work against its record, totals recomputed; exit 1 on problems, warnings alone exit 0 — and `commons adopt <file> [--until YYYY-MM-DD]` imports its catalog and pledges the collection so the next sync pins the works, refusing a problem package whole and dialing nothing | A starter collection itself — no collection is bundled with the software, only the tooling to build, check, and adopt one; license and provenance are the curator's signed claims, verified as present, never as true, and adopting pins on the next sync subject to the blocklist, key revocation, and the disk budget |
| Encrypted peer links: `serve --tls-cert cert.pem --tls-key key.pem` serves the shelf over HTTPS (TLS 1.2+), so catalog and chunks are not readable on the path; peers sync to the `https://` address verified against the system trust store, or pin a home shelf's self-signed certificate with `sync --tls-ca cert.pem` (only that anchor is trusted; verification is never skipped, and bad certificate material fails closed instead of serving plain HTTP). A home shelf with no certificate can skip minting one by hand: `serve --tls-auto [--tls-name <name-or-ip>]` generates a self-signed certificate once (needs the `openssl` command), keeps it owner-only in the data directory, reuses it on later serves so peers pin one stable file, and prints its SHA-256 fingerprint to check over a trusted channel; half a pair, an expired certificate, a name the certificate does not cover, or missing openssl all refuse to serve. Serving plain HTTP beyond loopback warns and points at `--tls-auto` | Encryption by default for every shelf — plain HTTP is still possible where the operator accepts it (it is not silently switched, since peers must dial `https://` and hold the pin), TLS hides content but not that two addresses talked, and a self-signed pin is only as trustworthy as the channel the certificate file arrived by |
| Shelf integrity audit: `doctor` is a read-only check of the shelf on disk — every held work is reassembled and hash-verified (missing, corrupt, and wrong-size chunks distinguished from a manifest that does not assemble into the work it names), catalog records and collections are signature-checked, pending partials are counted with their missing chunks, orphan chunks are counted with their bytes, unreadable state files are reported by name (including the fail-closed ones a node refuses to start on), key files are checked for usability and loose permissions, and storage is compared with the `--max-storage-mb` budget when one is given. Each problem and warning carries a suggested next step; exit code 1 means problems, 0 means healthy (warnings alone exit 0), and `--json` serves scripts and scheduled checks. It audits the directory directly without loading a node, so it creates nothing, rewrites nothing, and cannot silently drop the corruption it is looking for | Repairing what it finds is `repair`'s job (below), not doctor's; and if no peer holds a damaged work, that copy is lost. It hashes every held byte, so a large shelf takes a while, and the network-shaped bad days are rehearsed by `drill` below |
| Full shelf backup/restore: `backup <file>` writes one archive of the shelf's state files and chunks with a size/SHA-256 manifest — read-only, directly on the data directory like `doctor`, so a damaged shelf can still be backed up (damage included); it refuses to overwrite an existing archive, skips and reports unknown files and symlinks instead of sweeping them in, leaves the derived full-text index out (rebuilt after a restore), and leaves key files out unless `--include-keys`. `restore <file>` treats the archive as hostile: entry/size caps before extraction, only shelf state files, admitted key files, and `chunks/<64-hex>` paths may be written (traversal, symlink, and encrypted entries refuse the whole archive), every file is verified against the manifest in a staging directory and moved into place only when all of it checks out, the target must be a fresh or empty directory (never a merge or overwrite), restored keys get owner-only permissions, and `doctor` audits the result before the command reports success | Encryption — the archive is plain, so with `--include-keys` anyone holding the file can sign as you; store it like a key and encrypt it yourself if it leaves the machine. The manifest hashes catch corruption and alteration, but nothing is signed, so someone who rewrites both a file and the manifest is not detected — restore only backups whose source you trust, and keep a copy off the shelf's disk. The network-shaped bad days are rehearsed by `drill` below |
| Safe shelf repair: `repair` is the narrow fix after `doctor`, directly on the data directory and never loading a node. Dry run by default — it reports exactly what would change and changes nothing; only `--apply` mutates. It deletes only provably unusable data: orphan chunks no held or pending manifest references, and referenced chunks whose bytes no longer hash to their name (the manifest, pin, and catalog record stay, so a later sync re-fetches the missing chunks). It rewrites `records.json`/`collections.json`/`peers.json`/`holder_statements.json` dropping only entries that fail structural parsing or signature verification, plus expired announcements/statements, keeping every valid entry as parsed, and drops malformed `pinned.json` entries while keeping valid pins even when their manifest is missing. State rewrites are write-then-replace; `--json` serves scripts; exit code 1 means unrepairable problems remain, 0 means nothing to repair or the repairs applied cleanly. It suggests running `backup` first and `doctor` after, and creates no backup itself | Recovering lost bytes — deleting a corrupt chunk makes the work incomplete until a sync from a peer that holds it (or a backup restore) brings the chunk back, and if no peer holds it, that copy is lost. Key files, the fail-closed operator-choice files (trust/policy/declined/pledges/key statements), manifests, unknown files, and symlinks are reported, never touched or followed; a state file that is not parseable JSON at all is left exactly as it is and needs a backup restore or manual action, and orphan cleanup is refused while any manifest is unreadable, because then "referenced by nothing" cannot be proven. The network-shaped bad days are rehearsed by `drill` below |
| Bad-days drills: `drill [--json] [mass-node-loss|key-compromise]` rehearses the two network-shaped bad days end to end in temporary directories — an origin and most shelves are deleted and a fresh reader syncing only from the survivor must retrieve byte-identical verified works while `health` flags them at-risk (and a work whose every holder is gone must stay honestly unavailable: `get` fails, health says orphan, syncing from shelves that lack it conjures nothing); junk signed with a leaked curator key pins on a shelf, then the owner's signed revocation naming a successor propagates by sync and by catalog bundle, purges the junk, is refused thereafter, leaves other curators' records and pinned bytes exactly as documented, lets the successor publish, and signing with the dead key is refused. Synthetic works, in-process sync only, nothing dials the network, your shelf (`--data`) is never opened, read, or created, exit code 0 only when every step passes | Proof about the real world — a drill is an in-process rehearsal on one machine: it shows the mechanisms compose, not that a living network of independent volunteers exists or that any real shelf is reachable. Health counts sources seen serving, so a lost shelf keeps counting until its sighting expires; and if no node keeps a work, it disappears — the drill asserts the software says so instead of faking success |
| Local peer reputation: this shelf remembers what it itself observed at each peer address — catalog fetches that succeeded or failed, chunks whose bytes verified, chunks whose bytes did not (`reputation list`, `reputation reset [address]`) — and `sync-known` dials better peers first, picks a peer's best-known address, and skips an address that keeps failing for a bounded backoff (a minute doubling to at most an hour; `sync-known --force` dials anyway, and an explicit `sync <url>` is never skipped). Chunk fetching likewise asks better-known peers first. A missing chunk counts for nothing (most peers legitimately lack most chunks), and a catalog failure through a SOCKS5 proxy is not blamed on the peer, since it may be the proxy's | Shared reputation — deliberately: a gossiped score would be a Sybil and defamation machine, since fresh keys are free and a score nobody here observed proves nothing. A good score buys only being asked first; every record and chunk is verified exactly as for an unknown peer, and a peer that behaves for a while and then corrupts is caught by the same hashes, just asked first once |
| 671 passing tests and an end-to-end demo | Any central server, account, or delete switch |

**Status:** ~73% toward v1.0, defined as complete software (seed,
adversarial ingest hardening, discovery with peer directory files,
reader with local progress/bookmarks, resumable multi-peer fetching,
catalog bundles, operator policy, EPUB/PDF metadata prefill, bulk
folder import, fetch lists, in-place EPUB/PDF text reading,
reachability diagnosis, UPnP/NAT-PMP/PCP port mapping, replication health, curator blocklist with shared signed lists, serving rate limits, full-text search, faceted catalog search, curator key revocation/rotation, signed collection updates, preservation pledges, signed holder statements, SOCKS5 proxy sync/fetch/check, a persistent full-text index, TLS encrypted peer links, an installable command, a read-only shelf integrity audit (`doctor`), full shelf backup/restore, safe shelf repair (`repair`, dry run by default), bad-days drills (`drill`: mass node loss and curator key compromise rehearsed end to end), local peer reputation,
self-signed `--tls-auto` encrypted serving, and starter-commons
packages (`commons build/verify/adopt`), EPUB/PDF raster images in the reader, a first security-review package slice with a deterministic, coverage-guided parser fuzzer, EPUB internal links, and PDF internal links with the document outline done). The core loop — add, catalogue, replicate, survive the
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
network needs *many* small shelves more than a few big ones. See the
[operator guide](docs/OPERATOR.md) for the pinning policy, disk
budgets, unpinning, and backups.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and
[GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md). Preservationists,
librarians, translators, and protocol people are all welcome — this
project needs judgement about books as much as it needs code.

## License

MIT. See [LICENSE](LICENSE).
