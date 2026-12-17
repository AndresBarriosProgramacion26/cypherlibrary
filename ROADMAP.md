# CypherLibrary Roadmap

Percentages measure distance to **v1.0 as complete software**
(redefined 2026-12-12): everything a volunteer needs to run a
shelf and a reader needs to read, built and tested. A *living
network* — many independent volunteers, an independent security
review, a starter commons preserved by enough shelves — is the
post-1.0 goal below; software alone cannot produce it, so it no
longer sets the percentage. **v1.0 complete: 100%** (closed 2026-12-16: PDF JPEG 2000 and JBIG2 pixel decoding landed; final human-use acceptance passed install-from-zero with origin off and hash-verifiable work; the adversarial pass and the three hidden-client personas were recorded, the flaws they found fixed and re-verified; the site is published — "Livros livres, guardados por todos." Signing, physical cheap-Android proof, a living volunteer network and an independent security review are honest post-v1.0 limits, not gates) (seed,
adversarial ingest hardening, discovery with peer directory files,
reader with local progress/bookmarks, resumable multi-peer fetching,
catalog bundles, operator policy, EPUB/PDF metadata prefill, bulk
folder import, fetch lists, in-place EPUB/PDF text reading,
reachability diagnosis, UPnP/NAT-PMP/PCP port mapping, replication health,
curator blocklist with shared signed lists, serving rate limits, full-text search, faceted
catalog search, curator key revocation/rotation, signed
collection updates, preservation pledges, signed holder
statements, SOCKS5 proxy sync/fetch/check, a persistent full-text
index, TLS encrypted peer links, an installable `cypherlibrary`
command and a single-file app (`cypherlibrary.pyz`), a read-only shelf integrity audit (`doctor`), full shelf
backup/restore, safe shelf repair (`repair`), bad-days drills (`drill`), local peer reputation, and self-signed
`--tls-auto` encrypted serving, starter-commons packages
(`commons build/verify/adopt`), EPUB/PDF raster images in
the reader (CCITT fax scanned pages and one-bit image-mask stencils included), a security-review package (reviewer's pass done,
independent review post-1.0) with a deterministic parser fuzzer, EPUB internal links, PDF
internal links with the document outline, PDF inline
images, parallel chunk fetching, and speed-aware chunk
scheduling, linear-time CCITT two-dimensional fax
decoding, linear, budget-capped PDF object parsing, and
record grouping linear in catalog size for the health report,
full-text search, edition linking, and commons packaging, and
indexed single-work/edition lookups so a reader page no longer
scans the whole catalog, and pledge status linear in the works
it lists, and collection-target resolution that no longer
re-hashes every held collection, and collection listings that
carry IDs from the node's keys instead of re-hashing every
collection shown, an a reader that fits a phone screen, follows the system's dark mode, and is navigable by keyboard, screen reader, touch, and forced-colours themes (skip link, landmarks, labelled search, visible focus) and prints the work itself in black on white without navigation or forms, and indexed curator lookup so the reader
curator page no longer scans the whole catalog, sync ingest
that counts chunk references once instead of rescanning every
chunk on the shelf per work, and pruning (`unpin`, curator purge)
that answers from maintained chunk reference counts instead of
rescanning every chunk ID on the shelf to free one work, and a
curator purge (block/revocation/rotation) that answers from
maintained curator indexes instead of rescanning the whole
catalog per key, dropping only pending partials that purge
itself unvouched, and EPUB
float/clear/page-break/break-inside/orphans/widows/
text-align-last/width/max-width/min-width/
height/max-height/min-height/
inline-size/max-inline-size/min-inline-size/
block-size/max-block-size/min-block-size/
margin-top/margin-bottom/padding-top/padding-bottom/
border-radius and its physical/logical corner longhands/
box-shadow/
outline and its width/style/color/offset longhands/
columns/font-stretch/hyphens/
overflow-wrap/word-break/
text-decoration-style/text-decoration-thickness/
text-decoration-color/text-decoration-skip-ink/
text-underline-offset/text-underline-position/
text-emphasis-style/text-emphasis-color/
text-emphasis-position/color/language/
writing-mode/text-orientation/text-combine-upright
reading
that keeps pull quotes beside the prose, the heading
after them below it, a stated fresh page before a
part title apart from what precedes it, a passage
the book sets in two or three columns (``column-count``/
``column-width``/``columns``) keeping its columns and
the stated ``column-rule`` and ``column-gap``
between them, the stated ``column-fill`` (``auto``
filling each column in turn, ``balance-all``
balancing even across a spanner; the initial
``balance`` unstated), and a heading or figure spanning them
(``column-span: all``) at the full width, a heading
set condensed or expanded at that width, and
justified prose hyphenating where the book states
``hyphens: auto`` while a heading or URL it states
``hyphens: none`` for never breaks, a long URL or
identifier breaking inside the line where the book
states ``overflow-wrap: break-word``/``anywhere``
(the legacy ``word-wrap`` name read as the same
property) and CJK or identifier text breaking
between any characters or kept whole where it
states ``word-break: break-all``/``keep-all`` (the
initial ``normal`` of either unstated but resetting
an inherited breaking, the deprecated ``word-break:
break-word`` read as ``word-break: normal`` with
``overflow-wrap: anywhere``), a justified
paragraph's last line centred (or a signature
block's set at the end) where the book states
``text-align-last`` (the initial ``auto`` unstated
but resetting an inherited value, ``inherit``/
``unset`` keeping it, ``match-parent`` not read), a stated
``text-decoration-style: wavy`` (or ``double``/``dotted``/
``dashed``, or the style word in the ``text-decoration``
shorthand) keeping the book's lines drawn as stated while
a nested ``solid`` returns them to the plain line, a stated
``text-decoration-thickness`` (or the thickness token in
the shorthand) keeping them at the book's stated weight —
converted approximately to em, clamped, and bucketed to
one of a few fixed steps — while a nested ``auto`` returns
them to the usual weight, a stated
``text-decoration-color`` (or the colour token in the
shorthand) keeping them in the book's stated colour —
reduced to one canonical allowlisted named colour,
``transparent``, or ``#rrggbb`` hex value — while a
nested ``currentcolor`` returns them to the usual
colour and functional colours are not read, a stated
``text-decoration-skip-ink: none`` keeping them drawn
through descenders instead of breaking around them
while a nested ``auto`` returns them to the usual
breaking and ``all``/``inherit``/``unset`` and
functional values are not read, a stated
``text-underline-offset`` keeping the underline at
the book's stated distance from the words — a length
or percentage converted approximately to em, rounded
to the nearest hundredth, and kept only between
-0.5em and 1em — while a nested ``auto`` returns it
to the usual distance and a stated offset beyond the
bound, ``inherit``/``unset``, and functional values
are not read, a stated
``text-underline-position`` keeping the underline on
the book's stated side of the words —
``under``/``left``/``right`` alone or ``under
left``/``under right``, kept only in canonical
single-spaced lowercase form — while a nested
``auto`` returns it to the usual side and
``from-font``, ``inherit``/``unset``, and functional
values are not read, a stated
``text-emphasis-style``/``text-emphasis-color``/
``text-emphasis-position`` (or the
``text-emphasis`` shorthand, resetting the style
and colour longhands together in declaration
order and naming no position) keeping the
emphasis marks beside the book's words in the
book's stated colour on the book's stated side of
them — an allowlisted fill and/or shape keyword,
a canonical bounded colour, and an allowlisted
position keyword or pair, a bare half kept as
stated — while a nested ``none`` returns the
words to no marks, a nested ``currentcolor``
returns the marks to the usual colour, a nested
``over`` takes an enclosing ``under`` away, and
the string form, ``inherit``/``unset``, and
functional values are not read, the
read page
stating the work's catalog language — when the records
agree on a usable tag — and a passage stating its own
language with ``lang``/``xml:lang`` keeping it per block
and per run, so hyphenation and screen readers know
each passage's language, and a vertical book stating
``writing-mode: vertical-rl`` (or ``vertical-lr``)
reading in vertical columns per block, cell, and run,
a nested ``horizontal-tb`` passage switching back,
the vertical showing bounded in height so it wraps
into columns, and a stated ``text-orientation:
upright`` (or ``sideways``) keeping a vertical
column's glyphs upright (or turned with the column)
per block, cell, and run, a nested ``mixed`` passage
switching back, and a stated
``text-combine-upright: all`` (or ``digits 2``/
``digits 3``/``digits 4``) keeping a short run — a
year, a number — set horizontally inside a vertical
column (tate-chu-yoko) per block, cell, and run, a
nested ``none`` passage switching back;
``sideways-rl``/``sideways-lr``, ``sideways-left``,
``digits`` outside 2-4, and the vendor-prefixed
``-webkit-text-combine``/``-epub-text-combine``
spellings not read).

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
  the shelf is reachable. NAT-PMP done (2026-12-12):
  `map-port --protocol nat-pmp` asks the default gateway (or
  `--gateway`) over UDP 5351, for routers that offer NAT-PMP
  instead of UPnP, under the same bounded lease and
  unprivileged-port rules; replies are believed only from the
  gateway's own address/port echoing the internal port asked
  about, retransmitted on the RFC schedule, a granted port/lease
  different from the request is reported as granted, and an
  overlong lease or privileged granted port is deleted again and
  refused. `unmap-port --protocol nat-pmp` deletes by internal
  port. PCP done (2026-12-12): `map-port --protocol pcp`
  (RFC 6887 MAP, UDP 5351) asks the same gateway under the same
  bounds for routers/CGNAT gateways that offer PCP instead; the
  mapping nonce is recorded owner-only in `pcp-mapping.json`
  (re-running renews the same mapping, the nonce is printed for
  `--nonce` recovery, a corrupt record fails closed), replies
  are believed only from the gateway echoing nonce/protocol/
  internal port with options parsed within bounds, result codes
  are reported by RFC name, retransmission follows the RFC
  schedule, an epoch going backwards reports a gateway reboot,
  and `unmap-port --protocol pcp` deletes by nonce and requires
  the gateway to confirm. Relay serving done (2026-12-13): a
  shelf no inbound connection can reach (carrier-grade/double
  NAT) dials out to a relay someone reachable runs
  (`relay-serve`, registration token shared only with shelf
  owners it carries) with `serve --via-relay <url>`, long-polls
  for peer requests, and peers sync from `<relay>/s/<shelf-id>`
  with the same signed/hash-verified answers a direct shelf
  gives (one `Node.handle_get` serves both transports). The
  relay sees what it carries and can withhold it, but cannot
  forge it; peer paths are allowlisted to the five read-only
  shelf paths and rate-limited at the relay and the shelf, a
  shelf id is derived from its secret, so it cannot be claimed
  with another secret even after the relay prunes or restarts
  (secret kept owner-only
  in `relay.json`, never in a backup), and queues/shelves/
  answers are capped. Hardened (2026-12-13): handler threads and
  socket inactivity bounded (excess requests get 503), hostile
  field types refused instead of crashing a handler, and
  `relay.json` written atomically with permissions tightened on
  load. Reflexive address discovery done (2026-12-14):
  `reflexive-address <host:port>` asks a STUN server the operator
  names (RFC 5389 Binding; no built-in or default server, nothing
  asks on serve/announce/sync) what address it sees for this
  machine, and classifies the answer (public / carrier-grade NAT
  shared space / private / ...) with the same assessment as
  `check-address`. Replies are hostile input: believed only from
  the resolved server address/port asked, magic cookie and the
  96-bit random transaction ID echoing the request, declared
  length matching the datagram, attributes bounded, response
  capped, retransmits bounded inside the timeout; invalid
  replies are ignored and counted, an error response naming the
  transaction is reported with its sanitized code. A
  loopback/LAN server is allowed (the operator typed it) with a
  warning that it only proves the LAN side. UDP hole-punch
  probe done (2026-12-14): `punch-probe <host:port>` — both
  operators run it toward each other's reflexive address at
  roughly the same time; tiny probes from a fixed local UDP port
  (`--local-port`, ideally the port `reflexive-address`
  reported) for a capped window (at most 120 seconds, capped
  rate), counting only probe-shaped datagrams from the exact
  resolved peer address/port, an optional agreed `--token`
  riding as a truncated hash (never the token itself, never
  logged) to filter strays, wrong-source/wrong-shape/token
  mismatches ignored and counted (a probe from the peer's IP on
  a different port is named as the symmetric-NAT tell), sending
  continuing briefly after the first valid probe so the peer's
  side can open too, and no replies ever (no reflector/
  amplifier). Private/loopback peers allowed with a LAN-only
  warning; multicast/unspecified/broadcast refused; hostname
  resolved once. Integrated hole punching carrying shelf
  traffic, first slice done (2026-12-15): `punch-serve
  <host:port>` / `punch-sync <host:port>` — CypherLibrary (LIV)
  serving the relay's five read-only paths over the punched UDP
  path, fragmented (~1200-byte datagrams, ACK bitmap,
  retransmission on gaps/timer, bounded window/rounds/caps),
  only to the exact peer named and only after a stateless
  challenge cookie proves return-routability (no fragmented
  answer to a possibly spoofed source), optional agreed-token
  HMAC proof (wrong/absent token gets silence), serving rate
  limits, and the reader side syncing through a loopback-only
  bridge so verification is the existing HTTP sync's, unchanged.
  Punch invite done (2026-12-15): `punch-invite <host:port>
  <file>` writes a signed, expiring (at most 24 hours),
  owner-only invite naming the serving shelf's reflexive
  address and a generated token, so the reader runs only
  `punch-sync --invite <file>` and the serving side takes the
  token from its own invite (`punch-serve <reader-host:port>
  --invite <file>`); expired/altered/hostile invites are refused
  before anything dials, and the token is never printed.
  Punch invite check done (2026-12-15): `punch-invite-check
  <file> [--expect-inviter KEY]` inspects an invite before
  punch-sync — signature/window verified, inviter pseudonym and
  full key, serving address, issue/expiry and time remaining
  printed with the bearer-credential warning — dialing and
  resolving nothing and opening or creating no shelf, so the
  reader can compare the inviter key with the operator they
  expected (anyone can sign with their own key; an
  `--expect-inviter` mismatch, full key or 8+ hex prefix, is
  refused instead of reported as ok). Punch-sync inviter
  expectation done (2026-12-15): the same `--expect-inviter
  KEY` on `punch-sync --invite <file>` enforces the expectation
  at dial time — mismatch refused before any datagram,
  malformed expectation or the flag without `--invite` a usage
  error before the file is read — so forgetting the separate
  check cannot silently dial an unexpected inviter.
  Punch-serve reader invite done (2026-12-15): the reader
  issues an invite naming the reader's reflexive address and
  the serving side runs `punch-serve --reader-invite <file>
  [--expect-inviter KEY]` — peer address and token from the
  file, no hand-copied reader address, mismatch refused
  before any socket or datagram, conflicts and malformed
  expectations usage errors before the file is read.
  Punch-sync own invite done (2026-12-15): the reader
  presents the token from that same reader-issued file with
  `punch-sync --own-invite <file> <shelf-reflexive-host:port>`
  — token only, the serving address still named by hand,
  because the reader's invite names the reader's address;
  `--invite`/`--token`/`--expect-inviter` beside
  `--own-invite` and a missing server address are usage
  errors before the file is read, and a hostile or expired
  own invite is refused before any datagram.
  Punch-invite counterpart done (2026-12-15): whoever
  received an invite answers it with `punch-invite
  <own-reflexive-host:port> <file> --reply-to
  <received-file> [--expect-inviter KEY]` — a counterpart
  signed by their own key, naming their own address,
  reusing the received token, handed back out of band so
  `punch-serve --reader-invite <counterpart>` meets
  `punch-sync --invite <original>` (or the mirror) with no
  address hand-typed on either side. The received invite
  is verified first (refused = nothing written),
  `--expect-inviter` without `--reply-to` or malformed is
  a usage error, a mismatch is refused naming expected
  versus the full actual key, and the counterpart never
  outlives the invite it answers (default expiry is that
  invite's expiry; `--minutes` past the remaining window
  is refused, never silently capped). Holding the
  received file already meant holding its bearer token,
  so a counterpart grants no new power, but it is another
  bearer copy until expiry.
  Rendezvous/signaling done (2026-12-15): `rendezvous-serve`
  carries signed, expiring presences (`rendezvous-announce`,
  fetched by exact curator key only, no listing) and sealed
  introductions (`rendezvous-introduce` posts the reader's punch
  invite sealed to an encryption key the signed presence vouches
  for, so the server stores opaque ciphertext;
  `rendezvous-fetch` proves the curator key with a fresh signed,
  single-use-nonce proof, consumes the queue, unseals and
  verifies each invite, and writes it owner-only for
  `punch-serve --reader-invite`). The server cannot forge a
  presence or read an introduction; it can withhold either,
  replay a presence inside its window, and learns
  announcement/introduction metadata — posting a presence is
  opt-in and public to anyone who knows the key and asks that
  server. Still
  missing: both operators must still run at roughly the same
  time inside the window (no standing reachability), keepalive past the window (inside it both sides
  now probe to hold their mappings — serving every second,
  syncing after 15 idle seconds), traversal of
  endpoint-dependent or carrier-grade NAT (relay remains the
  fallback), parallel fetching over UDP (one answer at a time,
  sequential), and encryption of the UDP path (the token is
  not encryption; signatures/hashes protect integrity); and a probe from
  the same LAN cannot prove the internet path (hairpin), so the
  honest check is from another network.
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
  the loopback reader. Reading-state hardening done (2026-12-13):
  `reading.json` can arrive via a restored backup or copied shelf,
  so loading caps the file before parsing, refuses deeply nested
  JSON instead of crashing, requires exactly the fields written
  with status/percent in agreement, refuses far-future timestamps,
  keeps the newest duplicate, and cleans control characters from
  notes; saving writes through an exclusively created 0600
  temporary file and renames it over, never following a symlink
  planted at a predictable temporary name, and a failed save rolls
  memory back to what disk still holds. In-place EPUB reading done (2026-12-12):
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
  First-run reader guide done (2026-12-13): an empty shelf no
  longer dead-ends at "add a work or sync from a peer" — the
  reader home shows the three ways works arrive (add a book
  file / folder, sync from another shelf, import a catalog
  bundle or starter-commons package) with exact commands
  (single-file `.pyz` form included) and why there is no
  central catalogue to browse; a `/help` page linked from
  every page explains catalog-only vs held, local-only
  progress, and `doctor`/`backup`. The reader still dials
  nobody itself. Installable command done (2026-12-12): installing the package
  (`pip install .`) provides a `cypherlibrary` command (and
  `python -m cypherlibrary`), `--version`, and `read --open` to
  open the local reader in the default browser. Single-file app
  done (2026-12-13): `scripts/build_zipapp.py` builds
  `cypherlibrary.pyz`, a deterministic standard-library zipapp
  (allowlist only — package, generated entry point, license; sorted
  entries, fixed timestamps, same tree byte-identical) that runs
  every command with no install and nothing beyond Python 3.10+.
  The package's one native dependency (Ed25519 signing) cannot load
  from inside a zip archive, so a standard-library-only fallback
  with the same keys and signatures (RFC 8032 vector and
  cross-checked against the native library, malleable signatures
  refused) covers a bare interpreter; the native library is still
  preferred whenever installed, because the fallback is slower and
  not constant-time. Native Linux package done (2026-12-15):
  `scripts/build_deb.py` builds a deterministic, standard-library-only
  `.deb` (`cypherlibrary/debpackage.py`: `ar` + `control.tar.gz` +
  `data.tar.gz`, fixed timestamps/ordering, checksum file beside it,
  hostile-input `verify`) installing the single-file app, a
  `cypherlibrary` command, a `cypherlibrary-reader` launcher on a
  per-user shelf, and a desktop entry — clickable, no maintainer
  scripts. Native macOS bundle done (2026-12-15):
  `scripts/build_macos_app.py` builds a deterministic,
  standard-library-only `.zip` holding a clickable
  `CypherLibrary.app` (`cypherlibrary/macospackage.py`: sorted
  entries, zip-epoch timestamps, fixed modes with the launcher's
  executable bit preserved, checksum file beside it, hostile-input
  `verify`) wrapping the same single-file app, a launcher that
  finds Python 3.10+ and opens the reader on a per-user shelf
  under `~/Library/Application Support/CypherLibrary`, and an
  honest `README-FIRST.txt`. Native Windows package done
  (2026-12-16): `scripts/build_windows_package.py` builds a
  deterministic, standard-library-only `.zip` holding a
  `CypherLibrary` folder (`cypherlibrary/winpackage.py`: sorted
  entries, zip-epoch timestamps, fixed modes, checksum file beside
  it, hostile-input `verify`) wrapping the same single-file app, a
  CRLF `CypherLibrary.cmd` launcher that finds Python 3.10+ via the
  `py` launcher or `python` — running the version check, which
  rejects the Microsoft Store stub — and opens the reader on a
  per-user shelf under `%LOCALAPPDATA%\CypherLibrary`, a
  `manifest.json` recording the version and app hash, and an
  honest `README-FIRST.txt`. Still missing: signing the Linux,
  macOS, and Windows packages (optional post-v1.0 polish, not a
  gate or pending decision), an installer for someone without
  Python, and auto-update (a new version is a new file). EPUB raster images
  done (2026-12-12): the PNG/JPEG/GIF/WebP images a chapter embeds
  show where the chapter places them in reading order (an image
  inside a paragraph splits it there; figure/div/SVG-cover shapes
  keep their place; dropped or over-cap images vanish from the
  flow), with their alt text, addressed by index and served
  only when the reference resolves inside the archive, the manifest
  does not contradict the member's type, and the magic bytes match
  the claimed type (200 / 8 MiB caps, `nosniff`, sandbox policy).
  EPUB SVG images done (2026-12-13): an embedded `.svg` member
  (cover, diagram) shows in the flow, served only as a rebuild
  from an allowlist of drawing elements and presentation
  attributes — script, event handlers, foreign content, animation,
  filters, and external references stripped, links unwrapped,
  references surviving only as same-document fragments, inert CSS
  kept, bounded at 2 MiB / 10,000 elements / depth 64 and refused
  whole past the caps; the book's own SVG bytes are never served.
  Inline SVG done (2026-12-13): a drawing written directly in a
  chapter shows in the flow under the same sanitized rebuild
  (alt from `aria-label`/`title`/`<desc>`); an `<svg>` wrapping an
  `<image>` stays the cover shape and yields the raster it points
  at, and an empty or over-cap inline drawing shows nothing, its
  words never leaking as a paragraph. Inline SVG in HTML-fallback
  chapters done (2026-12-13): a chapter that is sloppy HTML rather
  than XHTML shows its inline drawings under the same sanitized
  rebuild (camelCase SVG names restored after HTML parsing
  lowercases them, cover-wrapper raster and skipped-markup rules
  as in the XML path, an unclosed drawing still shows at chapter
  end, an over-cap one is refused whole without leaking words).
  EPUB internal
  links done (2026-12-13): footnote markers and cross-references
  that resolve inside the book to a chapter of the reading order
  jump to that chapter in the reader (which also gains a contents
  list and chapter anchors); a link pointing outside the book, at
  a scheme, or at a file outside the reading order keeps its
  words and is never clickable, and the raw href never survives
  vetting. Jumps land on the chapter, not the exact footnote.
  PDF raster
  images done (2026-12-12): the images each page paints show
  where the page paints them, interleaved with its lines in
  content-stream (drawing) order — not visual position — one
  index per image object however many pages paint it, a second
  painting on the same page keeping its first place, an
  unservable painting vanishing from the flow, and a shown string
  merely mentioning ``/Name Do`` painting nothing —
  JPEG streams served as they are once their magic bytes agree,
  raw/Flate samples (gray/RGB/CMYK/indexed, 1–16 bits per
  component, PNG/TIFF predictors undone, SMask kept as alpha,
  inverted `/Decode` flipped) re-encoded as PNG under
  count/dimension/pixel/size caps, so a scanned PDF reads as its
  page images instead of reporting no text. PDF internal links
  and outline done (2026-12-13): the document outline
  (bookmarks) shows as a contents list and link annotations
  that jump inside the book are listed by target page, both
  jumping to the target page in the reader. A destination vets
  only when it resolves — explicit array, ``/GoTo`` action, or
  named destination (catalog name tree or legacy ``/Dests``) —
  to a page of the book's own page tree (or an in-range page
  number); URI/Launch/RemoteGoTo/JavaScript and every other
  action is dropped with its target, never clickable and never
  kept in the extracted data, and only the vetted page number
  survives, as with EPUB links. Outline titles decode as
  PDFDocEncoding or UTF-16 and are escaped; link/outline counts,
  outline depth/title, and annotations per page are capped, and
  hostile ``/Next``/``/First`` loops end. A link annotation
  carries no text and no rectangle is recovered, so links are
  listed by target page, not shown where the book places them,
  and jumps land on the page, not an exact spot. EPUB block
  structure done (2026-12-13): headings, list items, quotations,
  and preformatted blocks keep their kind (a fixed allowlist, in
  XHTML and HTML-fallback chapters alike) from extraction to the
  reader, which shows them below the chapter title instead of
  flattening every block into a paragraph. EPUB table structure
  done (2026-12-13): a row is a ``tr`` block carrying its cells
  (header flag, per-cell segments, empty cells keeping their
  column, all-empty rows dropped, at most 64 cells with the
  excess merged into the last so no words are lost), in XHTML
  and HTML-fallback chapters alike (unclosed cells/rows close
  the way browsers read them); the caption stays a paragraph, a
  nested table flattens into the cell holding it, an image
  inside a cell follows its row, links in cells are vetted like
  any link, and the reader renders consecutive rows as one
  table in a sideways-scrolling wrapper. EPUB merged cells
  done (2026-12-13): ``colspan``/``rowspan`` keep merged cells
  merged in XHTML and HTML-fallback chapters alike, as bounded
  integers — a row's grid is at most 64 columns wide (a column
  reserved per cell, excess claim cut to what remains), a
  rowspan is at most 1,000, a span that is not a plain positive
  integer (zero, negative, fractional, words, markup) reads as
  one, and the reader renders the integer, never the book's
  attribute text. EPUB text alignment done (2026-12-13): a
  block aligned by inline ``text-align`` or the older ``align``
  attribute keeps that alignment in the reader (a centred title
  page reads centred), inherited from a container unless the
  block states its own, in XHTML and HTML-fallback chapters
  alike — reduced to one of four allowlisted words, so no book
  CSS text reaches the page; stylesheets and classes are not
  read, so alignment stated only there stays unstated. EPUB
  logical alignment done (2026-12-13): the ``start``/``end``
  alignments modern books state for a signature, date, or
  attribution (``.end { text-align: end }``) survive the same
  way, kept as stated rather than resolved at extraction, so
  the reader's browser sets them against the block's own
  stated direction — ``end`` is the right in a left-to-right
  passage and the left in a right-to-left one; the older
  ``align`` attribute never carried the logical values, so
  ``align="start"`` states nothing, and ``match-parent`` /
  ``justify-all`` are not read. EPUB
  stylesheet alignment done (2026-12-13): a chapter's linked
  and embedded stylesheets — where most books actually state a
  centred title page, as a class rule — are read inside the
  archive only (a ``.css`` member the manifest does not
  contradict, or manifest ``text/css``; 16 sheets per chapter,
  512 KiB per sheet, 4 MiB per book, 2,000 rules, cached across
  chapters, indexed once per chapter for lookup so a book at
  the rule cap cannot make every element rescan every rule
  for every property) and reduced to alignment rules for simple
  element/class/id selectors under the browser cascade
  (specificity, source order, ``!important`` against inline
  style; the ``align`` attribute is a hint any rule beats), in
  XHTML and HTML-fallback chapters alike. At-rules (``@media``,
  ``@import``), combinators, pseudo-classes, attribute
  selectors, and every property but ``text-align``/
  ``vertical-align``/``list-style``/``list-style-type``/
  ``list-style-position``/``font-style``/
  ``font-weight``/``text-decoration`` (below) are not read,
  so no book CSS text reaches the page and no sheet can make the
  reader fetch anything. EPUB emphasis done (2026-12-13):
  ``<em>``/``<i>`` and ``<strong>``/``<b>`` keep their emphasis
  in the reader — nested, around and inside links, in table
  cells, wrapping whole blocks — in XHTML and HTML-fallback
  chapters alike (an unclosed emphasis ends with its block or
  cell, so one sloppy tag cannot italicize a chapter), reduced
  to the two allowlisted words ``em``/``strong`` and rebuilt
  around escaped text; plain text for search is unchanged.
  EPUB sub/superscript done (2026-12-13): ``<sub>``/``<sup>``
  keep their lowered/raised position the same way — footnote
  markers inside and around internal links, formula indices in
  table cells, nested with emphasis and with each other, XHTML
  and HTML-fallback alike, an unclosed tag ending with its
  block — as the allowlisted words ``sub``/``sup`` rebuilt
  around escaped text. EPUB CSS vertical-align done
  (2026-12-13): a marker raised by ``vertical-align: super``
  (or lowered by ``sub``) — inline or as a stylesheet class,
  the shape many books use instead of ``<sup>`` — keeps its
  position under the same cascade as alignment (specificity,
  source order, ``!important``), in links and table cells,
  XHTML and HTML-fallback alike, an unclosed span ending with
  its block; ``baseline`` puts a raised/lowered run back on
  the line and a stated position wins over the tag's default
  and any inherited one, while lengths, percentages, and
  table-cell values (``top``/``middle``/…) state layout this
  reader does not render and are not read. EPUB
  ordered lists done (2026-12-13): steps and references keep
  their numbers in the reader instead of flattening into
  bullets — ``ol start``, ``li value``, and ``reversed``
  (counting down from the item count in XHTML; a reversed
  HTML-fallback list with no start numbers in order, since a
  streaming parse cannot know the count yet) are counted at
  extraction, nested lists count separately, two lists back to
  back stay two, and a multi-paragraph item is counted once
  with its later paragraphs as continuations — only ``ul``/``ol``
  and a bounded integer reach the page, never the book's
  attribute text. EPUB list marker styles done (2026-12-13):
  a list that letters its sub-points (a, b, c) or numbers them
  in roman numerals keeps that marker — from the ``type``
  attribute (case-sensitive one-letter codes) or CSS
  ``list-style-type`` inline/stylesheet under the same cascade
  as alignment (the ``type`` hint loses to any rule, an item's
  own stated style wins over its list's), reduced to one of
  ten allowlisted words (decimal, letters, roman, bullet
  shapes, none) and re-checked at render, XHTML and
  HTML-fallback alike; the ``list-style`` shorthand states
  the style together with the position below, expanded to
  the two longhands in declaration order and resetting
  whichever it omits (``disc``/``outside``), a ``none``
  setting whichever of the type and the image is not
  otherwise stated, as CSS states it; marker images other
  than ``none`` and custom counter styles are not read — a
  shorthand naming one states nothing at all. EPUB definition lists done (2026-12-13): a
  glossary's term/definition pairing survives into the reader —
  ``dt``/``dd`` keep their kinds (a definition wrapped in a
  paragraph is still the definition), consecutive terms and
  descriptions group into one ``<dl>``, unclosed terms close as
  browsers read sloppy HTML, XHTML and HTML-fallback alike, and
  only the allowlisted kinds reach the page; plain text for
  search is unchanged.
  EPUB CSS font emphasis done (2026-12-13): emphasis stated
  by a class instead of a tag — ``.italic { font-style: italic;
  }``, ``.bold { font-weight: bold; }``, the shape many books
  use — keeps its emphasis under the same cascade as alignment
  (inline or stylesheet, specificity, source order,
  ``!important``), in links and table cells, XHTML and
  HTML-fallback alike, an unclosed span ending with its block;
  ``font-style``/``font-weight: normal`` (and numeric weights
  below 600) switch the emphasis off over a tag or inheritance,
  while ``lighter``, an ``oblique`` angle, and a variable-font
  weight state a degree this reader does not render and are
  not read. EPUB inline semantics done (2026-12-13):
  ``<code>`` (a command to copy exactly), ``<small>`` (fine
  print), and ``<s>``/``<del>``/``<strike>`` (struck-through
  text) keep their meaning the same way — nested, in links
  and table cells, XHTML and HTML-fallback alike, an unclosed
  tag ending with its block — as the allowlisted words
  ``code``/``small``/``s`` rebuilt around escaped text; CSS
  ``text-decoration: line-through`` (or the
  ``text-decoration-line`` longhand, which wins over the
  shorthand) states the strikethrough under the same cascade
  and ``none`` switches it off over a tag or inheritance.
  Underline/overline done (2026-12-13): ``<u>`` and CSS
  ``text-decoration: underline``/``overline`` keep the lines
  the book drew as the allowlisted words ``u``/``overline``,
  alone or combined with the strike in any order; a stated
  line adds to an inherited one, ``none`` switches all three
  off, and blink / decoration colour state
  nothing. Decoration style done (2026-12-14): a stated CSS
  ``text-decoration-style`` of ``double``/``dotted``/
  ``dashed``/``wavy`` — or the style word in the
  ``text-decoration`` shorthand (``underline wavy``) — inline
  or stylesheet class under the same cascade, the longhand
  winning over the shorthand, keeps how the book drew its
  lines as the allowlisted words ``decoration-double``/
  ``decoration-dotted``/``decoration-dashed``/
  ``decoration-wavy``, shown as the one fixed declaration
  each names on the element carrying the line; a nested
  stated style replaces an enclosing one and ``solid``
  returns the words to the plain line, while a shorthand
  naming a functional colour states nothing and
  the shorthand's resetting of the longhands it omits is
  not modelled. Decoration thickness done (2026-12-14):
  a stated CSS ``text-decoration-thickness`` — or the
  thickness token in the ``text-decoration`` shorthand
  (``underline 0.13em``) — inline or stylesheet class
  under the same cascade, the longhand winning over the
  shorthand, keeps how heavy the book drew its lines:
  a stated length/percentage is converted approximately
  to em (px against a 16px base, pt at 4/3px, a
  percentage of the font size), clamped to a sane range,
  and bucketed to the nearest of a few fixed steps,
  carried as the allowlisted words
  ``decoration-thickness-004``/``-006``/``-009``/``-013``/
  ``-019``/``-028`` (hundredths of an em) or
  ``decoration-thickness-from-font``, shown as the one
  fixed declaration each names on the element carrying
  the line, composing with a stated style; a nested
  stated thickness replaces an enclosing one and
  ``auto`` returns the words to the usual weight, while
  zero/negative/unitless/non-finite/vendor values and a
  shorthand naming a functional colour or a second
  thickness state nothing. The stated thickness itself
  is approximated, never kept exactly. Decoration
  color done (2026-12-14): a stated
  ``text-decoration-color`` (inline or stylesheet class
  under the same cascade, or the colour token in the
  ``text-decoration`` shorthand, the longhand winning
  over the shorthand) is reduced to one canonical
  colour — an allowlisted named colour, ``transparent``,
  or a ``#rrggbb`` hex value — carried as
  ``decoration-color:<colour>`` and shown as the one
  fixed declaration it names on the element carrying
  the line, composing with a stated style and
  thickness; a nested stated colour replaces an
  enclosing one and ``currentcolor`` returns the words
  to the usual colour, while functional colours
  (``rgb()``/``hsl()``/``var()``/``url()``), alpha hex
  forms, and ``inherit``/``unset`` are not read — an
  unread longhand colour states nothing while the line
  beside it still shows. Decoration skip-ink done
  (2026-12-14): a stated CSS
  ``text-decoration-skip-ink: none`` (inline or
  stylesheet class under the same cascade) keeps the
  book's lines drawn through descenders instead of
  breaking around them, carried as the allowlisted
  word ``decoration-skip-ink-none`` and shown as the
  one fixed declaration it names on the element
  carrying the line, composing with a stated style,
  thickness, and colour; a nested stated ``auto``
  returns the words to the usual breaking, while
  ``all``/``inherit``/``unset``/``initial``, functional
  values (``var()``/``calc()``/``url()``), and
  vendor-prefixed spellings are not read — an unread
  value states nothing while the line beside it still
  shows — and the ``text-decoration`` shorthand names
  no skip-ink choice, so it states nothing about it.
  Underline offset done (2026-12-14): a stated CSS
  ``text-underline-offset`` (inline or stylesheet
  class under the same cascade) keeps the book's
  underline at its stated distance from the words,
  reduced to one canonical bounded em value — a
  length in em/rem/px/pt or a percentage converted
  approximately to em (px against a 16px base, pt at
  4/3px, a percentage of the font size), rounded to
  the nearest hundredth, and kept only between
  -0.5em and 1em inclusive, a negative offset
  honoured within that bound as CSS allows — carried
  as ``decoration-underline-offset:<offset>`` and
  shown as the one fixed declaration it names on the
  element carrying the line, composing with a stated
  style, thickness, colour, and skip-ink choice; a
  nested stated offset replaces an enclosing one and
  ``auto`` returns the words to the usual distance,
  while a stated offset beyond either bound,
  unitless nonzero, ``from-font``,
  ``inherit``/``unset``/``initial``, functional
  values (``calc()``/``var()``/``url()``), non-finite
  amounts, and vendor-prefixed spellings are not
  read — an unread value states nothing while the
  line beside it still shows — and the
  ``text-decoration`` shorthand names no offset, so
  it states nothing about it. The stated distance
  itself is approximated, never kept exactly.
  Underline position done (2026-12-14): a stated CSS
  ``text-underline-position`` (inline or stylesheet
  class under the same cascade) keeps the book's
  underline on its stated side of the words — under
  them, or to their left or right in vertical text —
  kept only as an allowlisted keyword or keyword pair
  (``under``/``left``/``right`` alone or ``under
  left``/``under right``, in canonical single-spaced
  lowercase form), carried as
  ``decoration-underline-position:<position>`` and
  shown as the one fixed declaration it names on the
  element carrying the line, composing with a stated
  style, thickness, colour, skip-ink choice, and
  offset; a nested stated position replaces an
  enclosing one and ``auto`` returns the words to the
  usual side, while ``from-font``,
  ``inherit``/``unset``/``initial``, functional
  values (``var()``/``calc()``/``url()``), a keyword
  named twice, a pair the property does not allow
  (``left right``, ``left under``), and
  vendor-prefixed spellings are not read — an unread
  value states nothing while the line beside it still
  shows — and the ``text-decoration`` shorthand names
  no position, so it states nothing about it. The
  font's own preferred position (``from-font``) is
  never kept.
  Emphasis-mark style done (2026-12-14): a stated
  CSS ``text-emphasis-style`` (inline or stylesheet
  class under the same cascade) keeps the emphasis
  marks beside the book's words — a dot, circle,
  triangle, or sesame mark, filled or open — kept
  only as an allowlisted fill and/or shape keyword
  (``filled``/``open`` and/or ``dot``/``circle``/
  ``double-circle``/``triangle``/``sesame``, in
  canonical single-spaced lowercase form, the fill
  before the shape however the book ordered them; a
  bare fill or bare shape kept as stated, the
  omitted half left to the browser), carried as
  ``emphasis-style:<style>`` and shown as the one
  fixed declaration it names; a nested stated style
  replaces an enclosing one and ``none`` returns
  the words to no marks. The style tokens of the
  ``text-emphasis`` shorthand state it too.
  Emphasis-mark colour done (2026-12-14): a stated
  CSS ``text-emphasis-color`` (inline or stylesheet
  class under the same cascade) keeps the colour
  the book draws its marks in, kept only as a
  canonical allowlisted named colour,
  ``transparent``, or a ``#rrggbb`` hex value (a
  stated ``#rgb`` expanding to it), carried as
  ``emphasis-color:<colour>`` and shown as the one
  fixed declaration it names; a nested stated
  colour replaces an enclosing one and
  ``currentcolor``/``initial`` return the marks to
  the usual colour. The shorthand's colour token
  states it too, the shorthand resetting the style
  and colour longhands together, so declaration
  order decides between a shorthand and a longhand
  beside it, inline and in a stylesheet block
  alike, ``!important`` winning wherever it sits.
  The string form, ``inherit``/``unset``/``initial``
  (the shorthand whole), functional values
  (``rgb()``/``hsl()``/``var()``/``url()``), alpha
  hex forms, system colours, a fill or shape named
  twice, ``none`` beside another keyword, and
  vendor-prefixed spellings are not read — an
  unread value states nothing while the words
  beside it still show, and a shorthand naming one
  states nothing at all.
  Emphasis-mark position done (2026-12-14): a
  stated CSS ``text-emphasis-position`` (inline or
  stylesheet class under the same cascade) keeps
  which side of the words the book sets its marks
  on — over or under them in horizontal text, to
  their right or left in vertical text — kept only
  as an allowlisted keyword or keyword pair
  (``over``/``under`` alone or before
  ``right``/``left``, in canonical single-spaced
  lowercase form, the vertical keyword before the
  horizontal one however the book ordered them; a
  bare ``over``/``under`` kept as stated, the
  omitted half left to the browser), carried as
  ``emphasis-position:<position>`` and shown as
  the one fixed declaration it names; a nested
  stated position replaces an enclosing one, a
  stated ``over`` taking an enclosing ``under``
  away. The ``text-emphasis`` shorthand names no
  position, so it neither states nor resets it. A
  bare ``right``/``left``, ``none``, the string
  form, ``inherit``/``unset``/``initial``,
  functional values (``var()``/``calc()``/
  ``url()``), a keyword named twice, a pair the
  property does not allow, an extra keyword, and
  vendor-prefixed spellings are not read — an
  unread value states nothing while the words
  beside it still show at the position already
  carried.
  Text colour done (2026-12-14): a stated CSS
  ``color`` (inline or stylesheet class under the
  same cascade) keeps the colour the book sets its
  words in — the red-letter passage — kept only as
  a canonical allowlisted named colour or a
  ``#rrggbb`` hex value (a stated ``#rgb``
  expanding to it), carried as
  ``text-color:<colour>`` and shown as the one
  fixed declaration it names; a nested stated
  colour replaces an enclosing one and ``initial``
  returns the words to the usual colour.
  ``transparent`` is never kept, so stated words
  cannot be made invisible;
  ``currentcolor``/``inherit``/``unset`` keep the
  enclosing colour, functional colours, alpha hex
  forms, and system colours are not read, and a
  colour stated on the chapter's html/body is the
  page's own and is not read. The colour is the
  book's as stated and may contrast poorly with
  the reader's theme; display settings are
  unchanged and printing still forces black.
  ``<mark>``
  (highlighted text) and ``<q>`` (an inline quotation) keep
  their meaning the same way, as the allowlisted words
  ``mark``/``q``; a ``cite`` attribute is never read, and the
  browser shows the quotation marks, so the plain text gains
  none. ``<abbr>`` (an abbreviation; its ``title`` expansion is
  never read), ``<dfn>`` (the term being defined), ``<cite>``
  (a cited work's title), ``<kbd>`` (a key to press exactly),
  and ``<var>`` (a variable) keep their meaning the same way,
  as the allowlisted words ``abbr``/``dfn``/``cite``/``kbd``/
  ``var``. ``<ins>`` (text inserted into the work, the other
  half of an edit whose ``<del>`` half reads as struck
  through; ``cite``/``datetime`` never read) and ``<samp>``
  (sample program output) do too, as ``ins``/``samp``. A stated
  CSS ``text-transform`` (``uppercase``/``lowercase``/
  ``capitalize``, inline or stylesheet class, same cascade;
  ``none`` returns words to their own casing over inheritance,
  ``full-width`` not read) is shown, not rewritten — the plain
  text keeps the author's casing for search — as
  ``upper``/``lower``/``capitalize``. A stated CSS
  ``font-variant``/``font-variant-caps`` of ``small-caps``/
  ``all-small-caps`` (the chapter-opening line set in small
  caps by class; inline or stylesheet class, same cascade;
  ``normal`` switches it off over inheritance; the other
  caps values not read) is shown, not rewritten, the same
  way, as ``small-caps``/``all-small-caps``. A stated CSS
  ``font-variant-numeric`` (the table set in tabular
  figures by class, the running text in oldstyle ones;
  lining/oldstyle figures, proportional/tabular digits,
  diagonal/stacked fractions, ``ordinal``, ``slashed-zero``
  — at most one from each pair, kept in canonical order
  however the book ordered them; inline or stylesheet
  class, same cascade; ``normal`` switches it off over
  inheritance; a conflicting, duplicated, or functional
  value not read) is shown the same way, as one
  ``numeric:<setting>`` entry. A stated CSS
  ``font-variant-ligatures`` (the passage set without
  ligatures, the display line with discretionary ones;
  common/discretionary/historical ligatures and
  contextual alternates, each stated on or off — at
  most one from each pair, kept in canonical order
  however the book ordered them; inline or stylesheet
  class, same cascade; ``none`` is every ligature off,
  carried as stated, ``normal`` switches it off over
  inheritance; a conflicting, duplicated, or functional
  value not read) is shown the same way, as one
  ``ligatures:<setting>`` entry. A stated CSS
  ``font-variant-position`` (the footnote marker or
  formula index set with the font's own subscript or
  superscript forms; ``sub``/``super`` only; inline or
  stylesheet class, same cascade; ``normal`` switches
  it off over inheritance; a multiple or functional
  value not read) is shown the same way, as one
  ``variant-position:<position>`` entry. A stated CSS
  ``font-variant-east-asian`` (the passage set in
  traditional forms at full width, the ruby text in
  its own forms; a JIS or simplified/traditional
  variant, full/proportional width, ``ruby`` — at
  most one variant and one width beside ``ruby``,
  kept in canonical order however the book ordered
  them; inline or stylesheet class, same cascade;
  ``normal`` switches it off over inheritance; a
  conflicting, duplicated, or functional value not
  read) is shown the same way, as one
  ``east-asian:<setting>`` entry. A stated CSS
  ``font-variant-alternates`` (the passage set in
  historical forms, the display line with a named
  swash or styleset; ``historical-forms`` alone, or
  ``stylistic``/``styleset``/``character-variant``/
  ``swash``/``ornaments``/``annotation`` forms — at
  most one of each function, kept in canonical
  order however the book ordered them, each name a
  strictly bounded identifier; inline or stylesheet
  class, same cascade; ``normal`` switches it off
  over inheritance; a conflicting, duplicated,
  overlong, or hostile value not read) is shown the
  same way, as one ``alternates:<setting>`` entry.
  The ``font-variant`` shorthand states the caps,
  the numeric setting, the ligature setting, the
  position, the east-asian setting, and the
  alternates setting together and resets the ones
  it omits (``none`` alone stating ligatures off
  with the other five reset; ``historical-forms``
  its one alternates token, a functional
  alternates value there stating nothing at all),
  declaration order and ``!important`` deciding per
  longhand; a shorthand naming another sub-property
  (the other caps values) states nothing at all,
  and
  its resetting of those sub-properties is not
  modelled. A stated CSS ``font-kerning`` (the
  display line set with the font's own letter-pair
  spacing stated on, the passage with it stated
  off; ``normal``/``none`` only; inline or
  stylesheet class, same cascade; ``auto``
  switches it off over inheritance; a multiple,
  quoted, or functional value not read) is shown
  the same way, as one ``kerning:<setting>``
  entry — kerning is no part of the
  ``font-variant`` shorthand, so that shorthand
  neither states nor resets it, and the ``font``
  shorthand is not read, so its resetting of
  kerning is not modelled. A stated CSS
  ``text-justify`` (the justified passage spreading
  its extra space between words or between
  characters, the passage with that spreading
  stated off; ``inter-word``/``inter-character``/
  ``none`` only; inline or stylesheet class, same
  cascade; ``auto`` — the initial setting, which
  ``initial`` also states — switches it off over
  inheritance, while ``inherit``/``unset`` state
  nothing and keep the enclosing setting; a
  multiple, quoted, or functional value not read)
  is shown the same way, as one
  ``text-justify:<setting>`` entry — the setting
  only spreads space a justified line already has,
  so on a run the reader does not justify it
  changes nothing shown. A stated CSS
  ``line-break`` (the CJK passage breaking its
  lines loosely or strictly, the passage a break
  may fall around any character of; ``loose``/
  ``normal``/``strict``/``anywhere`` only; inline
  or stylesheet class, same cascade; ``auto`` —
  the initial setting, which ``initial`` also
  states — switches it off over inheritance,
  while ``inherit``/``unset`` state nothing and
  keep the enclosing setting; a multiple, quoted,
  or functional value not read) is shown the same
  way, as one ``line-break:<setting>`` entry — the
  setting only governs where a line may break, so
  on a run the browser does not break by CJK
  rules it may change nothing shown. A stated CSS
  ``hanging-punctuation`` (the passage whose
  opening quote hangs outside the margin, whose
  closing stop hangs at the line's end;
  ``first``/``allow-end``/``force-end``/``last``
  in canonical combination only, at most one of
  ``allow-end``/``force-end``; inline or
  stylesheet class, same cascade; ``none`` —
  the initial setting, which ``initial`` also
  states — switches it off over inheritance,
  while ``inherit``/``unset`` state nothing and
  keep the enclosing setting; a conflicting,
  duplicated, quoted, or functional value not
  read) is shown the same way, as one
  ``hanging-punctuation:<tokens>`` entry — the
  setting only moves punctuation at a line's
  edge, so in a browser without support for it
  the words keep the usual margins. A stated CSS
  ``font-synthesis`` (the passage forbidding faked
  bold/italic faces, the heading allowing only a
  faked weight; ``none`` or ``weight``/``style``/
  ``small-caps``/``position`` in canonical
  combination only, or its
  ``font-synthesis-weight``/``-style``/
  ``-small-caps``/``-position`` longhands stating
  one component (``auto``/``none``) at a time, the
  shorthand resetting every component it omits so
  declaration order decides between a shorthand
  and a longhand beside it and each longhand
  cascading on its own; inline or stylesheet
  class, same cascade; ``weight style`` — the
  initial setting, which ``initial`` also states —
  switches it off over inheritance, a longhand's
  ``initial`` stating its own initial component,
  while ``inherit``/``unset`` state nothing and
  keep the enclosing component; a conflicting,
  duplicated, quoted, or functional value not
  read) is shown the same way, as one
  ``font-synthesis:<tokens>`` entry — the setting
  only governs faces the reader's font lacks, so
  where the real face exists it changes nothing
  shown. A stated CSS ``text-wrap`` (the heading
  whose lines are balanced, the label kept on one
  line, the paragraph broken prettily;
  ``nowrap``/``balance``/``pretty``/``stable``
  only, or its ``text-wrap-mode``/
  ``text-wrap-style`` longhands stating the mode
  (``wrap``/``nowrap``) and the style (``auto``/
  ``balance``/``pretty``/``stable``) one
  component at a time, the shorthand resetting
  the component it omits so declaration order
  decides between them; inline or stylesheet
  class, same cascade, each longhand cascading
  on its own; ``wrap`` with ``auto`` — the
  initial pair, which ``initial`` also states —
  switches it off over inheritance, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing component; a combined,
  duplicated, quoted, or functional value not
  read) is shown the same
  way, as one ``text-wrap:<setting>`` entry
  (``nowrap-balance``/``nowrap-pretty``/
  ``nowrap-stable`` for a no-wrap mode carrying
  a stated style under it) — the
  setting only chooses where lines break, so
  ``balance``/``pretty``/``stable`` change nothing
  shown in a browser without support for them. A
  stated CSS ``font-optical-sizing`` (the display
  line set with the font's size-adjusted glyph
  shapes stated off, the passage with them stated
  on; ``auto``/``none`` only; inline or
  stylesheet class, same cascade; ``auto`` is
  the initial setting, which ``initial`` also
  states, and each of ``auto``/``none`` rides as
  stated over inheritance, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing setting; a multiple, quoted, or
  functional value not read; the ``font``
  shorthand and a stated variation axis not
  read) is shown the same way, as one
  ``font-optical-sizing:<setting>`` entry — the
  setting only governs glyph shapes a font can
  adjust for size, so where the reader's font
  has no such adjustment it changes nothing
  shown.
  A stated CSS ``font-variant-emoji`` (the passage
  whose hearts or copyright signs are set as text,
  the one whose are set as emoji;
  ``normal``/``text``/``emoji``/``unicode`` only;
  inline or stylesheet class, same cascade;
  ``normal`` is the initial setting, which
  ``initial`` also states, and each setting rides
  as stated over inheritance, while
  ``inherit``/``unset`` state nothing and keep the
  enclosing setting; a multiple, quoted, or
  functional value not read; the ``font-variant``
  shorthand's own emoji keywords and its resetting
  of this setting, and the ``font`` shorthand's
  resetting of it, not modelled) is shown the same
  way, as one ``font-variant-emoji:<setting>``
  entry — the setting only governs characters with
  both a text and an emoji presentation, so
  elsewhere, and in a browser without support for
  the property, it changes nothing shown.
  A stated CSS ``text-rendering`` (the display
  heading set for geometric precision, the dense
  passage set for legibility, the label set for
  speed; ``auto``/``optimizeSpeed``/
  ``optimizeLegibility``/``geometricPrecision``
  only, in canonical camelCase however the book
  cased it; inline or stylesheet class, same
  cascade; ``auto`` is the explicit reset, and
  each setting rides as stated over inheritance,
  while ``inherit``/``initial``/``unset`` state
  nothing and keep the enclosing setting; a
  multiple, quoted, or functional value not
  read) is shown the same way, as one
  ``text-rendering:<setting>`` entry — the
  setting only hints how the browser sets the
  words, so where it has no such trade-off to
  make, and in a browser without support for
  the property, it changes nothing shown.
  A stated CSS ``ruby-position`` (the annotation
  set below its base, between its characters, or
  over/under with a stated side; ``under``/
  ``inter-character``/``over left``/``over
  right``/``under left``/``under right`` only, in
  canonical order however the book ordered or
  cased them; inline or stylesheet class, same
  cascade; ``over`` alone is the initial position
  and rides unstated, stating it — or ``initial``
  — only resetting an inherited position, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing position; a multiple, quoted, or
  functional value not read) is shown the same
  way, as one ``ruby-position:<position>`` entry
  on the run and the one fixed declaration on
  the rebuilt ruby group — the position only
  places a ruby annotation the book itself
  states, no annotation is invented, so
  elsewhere, and in a browser without ruby
  layout support for it, it changes nothing
  shown. A stated CSS ``ruby-align`` (the
  annotation spread against its base when their
  lengths differ, flush with the start, centred,
  or spread to the edges; ``start``/``center``/
  ``space-between`` only, however the book cased
  them; inline or stylesheet class, same
  cascade; ``space-around`` is the initial
  alignment and rides unstated, stating it — or
  ``initial`` — only resetting an inherited
  alignment, while ``inherit``/``unset`` state
  nothing and keep the enclosing alignment, and
  ``normal`` is not a ruby alignment; a
  multiple, quoted, or functional value not
  read) is shown the same way, as one
  ``ruby-align:<alignment>`` entry on the run
  and the one fixed declaration on the rebuilt
  ruby group — the alignment only spreads a ruby
  annotation the book itself states, no
  annotation is invented, so elsewhere, and in a
  browser without ruby layout support for it, it
  changes nothing shown. A stated CSS
  ``ruby-overhang`` (whether a ruby annotation
  wider than its base may overhang the words
  beside it; ``none`` only, however the book
  cased it; inline or stylesheet class, same
  cascade; ``auto`` is the initial value and
  rides unstated, stating it — or ``initial`` —
  only resetting an inherited value, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing value, and ``normal`` is not a
  ruby overhang; a multiple, quoted, or
  functional value not read) is shown the same
  way, as one ``ruby-overhang:<value>`` entry on
  the run and the one fixed declaration on the
  rebuilt ruby group — the value only bounds a
  ruby annotation the book itself states, no
  annotation is invented, so elsewhere, and in a
  browser without ruby layout support for it, it
  changes nothing shown. A stated CSS
  ``ruby-merge`` (whether each ruby annotation
  stays with its own base or annotations over
  neighbouring bases may merge into one;
  ``separate``/``collapse``, however the book
  cased it; inline or stylesheet class, same
  cascade; ``auto`` is the initial value and
  rides unstated, stating it — or ``initial`` —
  only resetting an inherited value, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing value, and ``normal``/``none``
  are not ruby merges; a multiple, quoted, or
  functional value not read) is shown the same
  way, as one ``ruby-merge:<value>`` entry on
  the run and the one fixed declaration on the
  rebuilt ruby group — the value only groups a
  ruby annotation the book itself states, no
  annotation is invented, so elsewhere, and in a
  browser without ruby layout support for it, it
  changes nothing shown. A stated CSS
  ``tab-size`` (how wide a tab character is set,
  as a ``pre``/code block states it; a plain
  non-negative number up to 64, or a length in
  px up to 512, em/rem up to 32, or ch up to
  64, canonicalised however the book wrote it;
  inline or stylesheet class, same cascade;
  ``8`` is the initial size and rides unstated,
  stating it — or ``normal``/``initial`` — only
  resetting an inherited size, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing size; a negative, over-bound,
  multiple, quoted, or functional value not
  read) is shown the same way, as one
  ``tab-size:<size>`` entry on the run and the
  one fixed declaration it names — the size only
  widens or narrows tab characters the book
  itself states, no tab is invented, so where a
  passage has none it changes nothing shown. A
  stated CSS ``caption-side`` (which side of
  its table the book places the table caption
  on; only ``top``/``bottom`` read — the sides
  the current CSS table model states, the
  older ``left``/``right`` sides not read;
  inline or stylesheet class, same cascade;
  ``top`` is the initial side and rides
  unstated, stating it — or ``initial`` — only
  resetting an inherited side, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing side; a multiple, quoted, or
  functional value not read) is shown the same
  way, as one ``caption-side:<side>`` entry on
  the run and the one fixed declaration it
  names — the side only places a table caption
  the book itself states, no caption is
  invented, and this reader rebuilds a caption
  as a paragraph of its own outside the table
  grid, so the carried side does not move it
  in the current layout. A
  stated CSS ``empty-cells`` (whether the
  borders and backgrounds of the book's empty
  table cells are shown; only ``show``/``hide``
  read — the values the CSS table model
  states; inline or stylesheet class, same
  cascade; ``show`` is the initial value and
  rides unstated, stating it — or ``initial``
  — only resetting an inherited value, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing value; a multiple, quoted, or
  functional value not read) is shown the same
  way, as one ``empty-cells:<value>`` entry on
  the run and the one fixed declaration it
  names — the value only governs empty table
  cells the book itself states, no cell is
  invented, and an empty cell carries no run
  of words for it to ride on, so the carried
  value does not hide any cell's borders or
  background in the current layout. A
  stated CSS ``border-collapse`` (whether
  adjoining table cell borders are merged
  into one; only ``separate``/``collapse``
  read — the values the CSS table model
  states; inline or stylesheet class, same
  cascade; ``separate`` is the initial value
  and rides unstated, stating it — or
  ``initial`` — only resetting an inherited
  value, while ``inherit``/``unset`` state
  nothing and keep the enclosing value; a
  multiple, quoted, or functional value not
  read) is shown the same way, as one
  ``border-collapse:<value>`` entry on the
  run and the one fixed declaration it
  names — the value only governs table cell
  borders the book itself states, no border
  is invented, and this reader's own table
  layout collapses borders by default, the
  carried value riding on the run's span, so
  a stated ``separate`` does not separate
  the table's borders in the current layout.
  A stated CSS ``table-layout`` (how the
  book's table column widths are sized;
  only ``auto``/``fixed`` read — the values
  the CSS table model states; inline or
  stylesheet class, same cascade; ``auto``
  is the initial value and rides unstated,
  stating it — or ``initial`` — only
  resetting a carried value, while
  ``inherit``/``unset`` state nothing and
  keep the value already carried; the
  property does not inherit, so the value
  rides only inside the element stating
  it, as a stated ``float`` does; a
  multiple, quoted, or functional value not
  read) is shown the same way, as one
  ``table-layout:<value>`` entry on the run
  and the one fixed declaration it names —
  this reader rebuilds tables in its own
  grid and the carried value rides on the
  run's span, so a stated ``fixed`` only
  governs column sizing where the browser
  applies it to the rebuilt table, and does
  not by itself size that table's columns
  in the current layout.
  A stated CSS ``border-spacing`` (how far apart
  adjoining table cell borders sit when they are
  kept separate; only one canonical bounded
  length, or a horizontal and a vertical one,
  read — px up to 512, em/rem up to 32, ch up to
  64, or a unitless ``0``, the stated arity kept
  even when both lengths are equal; inline or
  stylesheet class, same cascade; ``0`` is the
  initial value and rides unstated, stating it —
  or ``initial`` — only resetting an inherited
  value, while ``inherit``/``unset`` state
  nothing and keep the enclosing value, as the
  property inherits; a negative, over-bound,
  unitless-nonzero, percentage, multiple,
  quoted, or functional value not read) is shown
  the same way, as one
  ``border-spacing:<value>`` entry on the run
  and the one fixed declaration it names — this
  reader rebuilds tables with ``border-collapse:
  collapse`` by default, where spacing has no
  effect, and the carried value rides on the
  run's span, so it does not space the rebuilt
  table's cells in the current layout; no
  spacing is invented.
  A stated CSS ``list-style-position`` (where a
  list item's marker sits — ``inside`` flowing
  with the item's text, ``outside`` hanging
  beside it; only that one allowlisted keyword
  read; inline or stylesheet class, same
  cascade; ``outside`` is the initial value and
  rides unstated, stating it — or ``initial``
  — only resetting an inherited value, while
  ``inherit``/``unset`` state nothing and keep
  the enclosing value, as the property
  inherits; a keyword beside another, a keyword
  twice, ``revert``, and quoted or functional
  values not read; the ``list-style`` shorthand
  states it together with the marker style,
  expanded to the two longhands in declaration
  order and resetting an omitted position to
  ``outside``, a shorthand naming an image
  other than ``none`` stating nothing at all)
  is shown the same way, as one
  ``list-style-position:<value>`` entry on the
  run and the one fixed
  ``list-style-position:inside`` declaration —
  this reader rebuilds lists in its own markup
  and the carried value rides on the run's
  span, so it may not move the rebuilt marker
  in the current layout; no marker is
  invented. A stated CSS ``text-overflow``
  (how text cut off where it overflows its
  box is marked — ``ellipsis`` with an
  ellipsis, ``clip`` cut plain; only that
  one allowlisted keyword read; inline or
  stylesheet class, same cascade; ``clip``
  is the initial value and rides unstated,
  stating it — or ``initial`` — only
  resetting a carried value, while
  ``inherit``/``unset`` state nothing and
  keep the value already carried, as the
  property does not inherit and rides only
  inside the element stating it; a keyword
  beside another (the two-value form
  included), a keyword twice, a quoted
  string value, ``revert``, and functional
  values not read, the book's own
  truncation string never emitted) is
  shown the same way, as one
  ``text-overflow:<value>`` entry on the
  run and the one fixed
  ``text-overflow:ellipsis`` declaration —
  the value only has visual effect when
  content overflows a non-wrapping box,
  which this reader's rebuilt wrapping
  layout generally does not produce, so it
  may not visibly truncate anything; no
  truncation is invented. A stated CSS
  ``font-size-adjust`` (the x-height ratio
  the book asks a fallback font to be
  scaled to, so the text stays legible
  when the first-choice font is missing;
  only that one canonical bounded number
  from 0 to 2, or ``from-font``, read;
  inline or stylesheet class, same
  cascade; ``none`` is the initial value
  and rides unstated, stating it — or
  ``initial`` — only resetting an
  inherited value, while
  ``inherit``/``unset`` state nothing and
  keep the enclosing value, as the
  property inherits; a negative or
  over-bound number, a percentage, a unit,
  an exponent form, a metric-named form, a
  value beside another, a value twice,
  ``revert``, and functional values not
  read, and the ``font`` shorthand's
  resetting of the value not modelled) is
  shown the same way, as one
  ``font-size-adjust:<value>`` entry on
  the run and the one fixed
  ``font-size-adjust`` declaration it
  names — the value only scales a fallback
  font the browser substitutes, so where
  the browser lacks support for it
  (``from-font`` is the newer value) or
  the stated ratio already matches the
  font in use, it changes nothing shown;
  no font is invented or kept. A stated CSS
  ``text-spacing-trim`` (how much of the
  built-in spacing around CJK fullwidth
  punctuation the book asks the browser to
  trim; only that one allowlisted keyword —
  ``normal``, ``space-all``, ``space-first``,
  ``trim-start``, ``trim-both``, or
  ``trim-all``, lowercase however the book
  cased it — read; inline or stylesheet
  class, same cascade; ``normal`` is the
  initial value and rides as stated, stating
  it — or ``initial`` — resetting an
  inherited value, while ``inherit``/``unset``
  state nothing and keep the enclosing
  value, as the property inherits; a keyword
  beside another, a keyword twice,
  ``revert``, quoted and functional values,
  and vendor-prefixed spellings not read, and
  no shorthand read as resetting it) is
  shown the same way, as one
  ``text-spacing-trim:<value>`` entry on
  the run and the one fixed
  ``text-spacing-trim`` declaration it
  names — the value only governs CJK
  fullwidth punctuation, so elsewhere — and
  in a browser without support for the
  property — it changes nothing shown. A stated CSS
  ``text-autospace`` (whether the
  browser puts a small automatic space
  between CJK ideographs and
  neighbouring Latin letters, digits, or
  punctuation; only ``no-autospace``, or
  the allowlisted tokens
  ``ideograph-alpha``,
  ``ideograph-numeric``, and
  ``punctuation`` in that canonical
  order, each at most once, however the
  book ordered or cased them — read;
  inline or stylesheet class, same
  cascade; ``normal`` is the initial
  value and rides unstated, stating it
  — or ``initial`` — resetting an
  inherited value, while
  ``inherit``/``unset`` state nothing
  and keep the enclosing value, as the
  property inherits; a token twice,
  ``normal`` or ``no-autospace`` beside
  another token, ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not read,
  and no shorthand read as resetting
  it) is shown the same way, as one
  ``text-autospace:<value>`` entry on
  the run and the one fixed
  ``text-autospace`` declaration it
  names — the value only governs the
  spacing between CJK ideographs and
  neighbouring Latin letters, digits,
  or punctuation, so elsewhere — and
  in a browser without support for the
  property — it changes nothing shown. A stated CSS
  ``unicode-bidi`` (how the passage
  takes part in the bidirectional
  ordering of mixed-direction text;
  only ``embed``, ``isolate``,
  ``bidi-override``,
  ``isolate-override``, or
  ``plaintext``, lowercase however the
  book cased it — read; inline or
  stylesheet class, same cascade;
  ``normal`` is the initial value and
  rides unstated, stating it — or
  ``initial``/``unset`` — resetting a
  carried value, as the property does
  not inherit and rides only inside
  the element stating it, while
  ``inherit`` states nothing and keeps
  the carried enclosing value; a
  keyword beside another, a keyword
  twice, ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not read,
  and no shorthand read as resetting
  it) is shown the same way, as one
  ``unicode-bidi:<value>`` entry on
  the run and the one fixed
  ``unicode-bidi`` declaration it
  names — the value only governs the
  bidirectional ordering of
  mixed-direction text, so in
  single-direction text it changes
  nothing shown, and the
  ``<bdi>``/``<bdo>`` elements are
  still not read. A stated CSS
  ``image-rendering`` (how the browser
  scales the book's images when it
  shows them larger or smaller than
  their own size; only ``auto``,
  ``smooth``, ``high-quality``,
  ``crisp-edges``, or ``pixelated``,
  lowercase however the book cased it
  — read; inline or stylesheet class,
  same cascade; ``auto`` is the
  initial value and rides as stated,
  stating it — or ``initial`` —
  resetting an inherited value, as the
  property inherits, while
  ``inherit``/``unset`` state nothing
  and keep the enclosing value; a
  keyword beside another, a keyword
  twice, ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not read,
  and no shorthand read as resetting
  it) is shown the same way, as one
  ``image-rendering:<value>`` entry on
  the run — the inherited value,
  stamped on each image inside the
  passage, the image's own stated
  value winning — and the one fixed
  ``image-rendering`` declaration it
  names, on the run and on the image
  the reader already renders — the
  value only governs how the browser
  scales images the reader already
  renders, no image invented or
  upscaled by the reader, so at an
  image's own size — and in a browser
  without support for the property —
  it changes nothing shown. A stated
  CSS ``object-fit`` (how the browser
  fits the book's images into their
  box; only ``fill``, ``contain``,
  ``cover``, ``none``, or
  ``scale-down``, lowercase however
  the book cased it — read; inline or
  stylesheet class, same cascade;
  ``fill`` is the initial value and
  rides as stated, stating it — or
  ``initial`` — resetting a carried
  value, though the property does not
  inherit and the carried value rides
  only inside the element stating it,
  while ``inherit``/``unset`` state
  nothing and keep the enclosing
  value; a keyword beside another, a
  keyword twice, ``revert``, quoted
  and functional values, and
  vendor-prefixed spellings not read,
  and no shorthand read as resetting
  it) is shown the same way, as one
  ``object-fit:<value>`` entry on the
  run — the carried value, stamped on
  each image inside the passage, the
  image's own stated value winning —
  and the one fixed ``object-fit``
  declaration it names, on the run and
  on the image the reader already
  renders — the value only governs
  how the browser fits images the
  reader already renders into their
  box, no image invented or cropped
  by the reader, so where the box
  follows the image's own size and
  shape — and in a browser without
  support for the property — it
  changes nothing shown. A stated CSS ``object-position``
  (where inside its box the browser
  places the book's images; only the
  canonical form — one or two tokens,
  each
  ``left``/``center``/``right``/``top``/``bottom``
  or a percentage from ``0%`` to
  ``100%`` with bounded decimals,
  lowercase however the book cased it, a
  keyword pair written horizontal first
  however the book ordered it, a single
  token carried as stated, and a
  percentage pair keeping its stated
  order — read; inline or stylesheet
  class, same cascade; ``50% 50%`` is
  the initial value and rides as stated,
  stating it — or ``initial`` —
  resetting a carried value, though the
  property does not inherit and the
  carried value rides only inside the
  element stating it, while
  ``inherit``/``unset`` state nothing
  and keep the enclosing value; lengths,
  the three- and four-token offset
  forms, a keyword twice or beside its
  opposite on the same axis, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not read,
  and no shorthand read as resetting it)
  is shown the same way, as one
  ``object-position:<value>`` entry on
  the run — the carried value, stamped
  on each image inside the passage, the
  image's own stated value winning — and
  the one fixed ``object-position``
  declaration it names, on the run and
  on the image the reader already
  renders — the value only governs where
  the browser places images the reader
  already renders inside their box, it
  matters when ``object-fit`` crops or
  letterboxes, no image invented or
  cropped by the reader, so at an
  image's natural size, where the box
  follows the image's own size and shape
  — and in a browser without support for
  the property — it may change nothing
  shown. A stated CSS ``aspect-ratio``
  (the shape the browser gives the
  box of the book's images and
  containers; only the canonical
  form — ``auto``, a bounded ratio
  such as ``4 / 3`` (each side a
  positive number no more than
  10000 with bounded decimals,
  padding dropped, a whole-number
  ratio reduced to its simplest
  terms, and the quotient itself
  between 1/100 and 100), or
  ``auto`` beside that ratio,
  written ``auto`` first however
  the book ordered it — read;
  inline or stylesheet class, same
  cascade; ``auto`` is the initial
  value and rides as stated,
  stating it — or ``initial`` —
  resetting a carried value, though
  the property does not inherit and
  the carried value rides only
  inside the element stating it,
  while ``inherit``/``unset`` state
  nothing and keep the enclosing
  value; a ratio stated twice,
  ``auto`` twice or beside anything
  but one ratio, a zero, negative,
  or out-of-bounds side or
  quotient, ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not
  read, and no shorthand read as
  resetting it) is shown the same
  way, as one
  ``aspect-ratio:<value>`` entry on
  the run — the carried value,
  stamped on each image inside the
  passage, the image's own stated
  value winning — and the one fixed
  ``aspect-ratio`` declaration it
  names, on the run and on the
  image the reader already renders
  — the value only governs the
  shape of the box of images and
  passages the reader already
  renders, no image invented or
  resized by the reader and the
  container box itself not
  recreated, so where the box
  follows the image's own size and
  shape — and in a browser without
  support for the property — it may
  change nothing shown.
  A stated CSS ``image-orientation``
  (whether the browser applies the
  EXIF orientation metadata of the
  book's images when it shows them;
  only one allowlisted keyword —
  ``none`` or ``from-image``,
  lowercase however the book cased
  it — read; inline or stylesheet
  class, same cascade;
  ``from-image`` is the initial
  value and rides as stated,
  stating it — or ``initial`` —
  resetting a carried value, though
  the property does not inherit and
  the carried value rides only
  inside the element stating it,
  while ``inherit``/``unset`` state
  nothing and keep the enclosing
  value; the deprecated angle and
  flip forms, a keyword beside
  another, a keyword twice,
  ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not
  read, and no shorthand read as
  resetting it) is shown the same
  way, as one
  ``image-orientation:<value>``
  entry on the run — the carried
  value, stamped on each image
  inside the passage, the image's
  own stated value winning — and
  the one fixed
  ``image-orientation`` declaration
  it names, on the run and on the
  image the reader already renders
  — the value only governs whether
  the browser applies EXIF
  orientation to images the reader
  already renders, no image
  invented or rotated by the
  reader, so an image without EXIF
  orientation metadata — and a
  browser without support for the
  property — is unaffected.
  A stated CSS ``box-sizing``
  (whether a stated width or height
  covers the content alone or the
  padding and border too — the
  universal-selector reset many
  books state for every box; only
  one allowlisted keyword —
  ``content-box`` or ``border-box``,
  lowercase however the book cased
  it — read; inline or stylesheet
  class, same cascade;
  ``content-box`` is the initial
  value and rides as stated,
  stating it — or ``initial`` —
  resetting a carried value, though
  the property does not inherit and
  the carried value rides only
  inside the element stating it,
  while ``inherit``/``unset`` state
  nothing and keep the enclosing
  value; a keyword beside another,
  a keyword twice, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not
  read, and no shorthand read as
  resetting it) is shown the same
  way, as one
  ``box-sizing:<value>`` entry on
  the run — the carried value,
  stamped on each image inside the
  passage, the image's own stated
  value winning — and the one fixed
  ``box-sizing`` declaration it
  names, on the run and on the
  image the reader already renders
  — the value only governs how a
  stated width or height is counted
  for boxes the reader already
  renders with width, border, or
  padding, no box, width, border,
  or padding invented by the reader
  and the container box itself not
  recreated, so where a box states
  no width or height, or has no
  padding or border to count — and
  in a browser without support for
  the property — it may change
  nothing shown.
  A stated CSS ``text-size-adjust``
  (how much the book asks a mobile
  browser to inflate its text when
  it autosizes it for a small
  screen — the ``100%`` many books
  state so their text is not
  inflated past the size they set,
  or ``none`` to forbid the
  inflation outright; only
  ``none``, ``auto``, or one
  canonical bounded percentage
  from 0% to 1000%, a leading
  ``+``/zeros and trailing
  fraction zeros stripped, read;
  inline or stylesheet class, same
  cascade; ``auto`` is the initial
  value and rides as stated,
  stating it — or ``initial`` —
  resetting a carried value, as
  the property inherits, while
  ``inherit``/``unset`` state
  nothing and keep the enclosing
  value; a negative or over-bound
  percentage, a unit other than
  ``%``, a bare number, an
  exponent form, a value beside
  another, a value twice,
  ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not
  read, and no shorthand read as
  resetting it) is shown the same
  way, as one
  ``text-size-adjust:<value>``
  entry on the run and the one
  fixed ``text-size-adjust``
  declaration it names — the value
  only governs mobile text
  autosizing, no size invented by
  the reader and only the
  unprefixed declaration emitted,
  so on a desktop browser, which
  may ignore the property, and
  where no autosizing happens, it
  changes nothing shown.
  A stated CSS ``quotes``
  (the quotation marks a ``<q>``
  shows, outer pair first, then
  the nested pairs — the ``«``
  ``»`` a Portuguese or French
  book states, with ``“`` ``”``
  nested inside, or ``none`` for
  a book whose quotations carry
  no marks; only ``none``,
  ``auto``, or one to four pairs
  of quoted strings, each one or
  two characters drawn only from
  a fixed set of quotation
  characters, carried in
  canonical form as the marks
  joined by ``|``, read; inline
  or stylesheet class, same
  cascade; ``auto`` is the
  initial value and rides as
  stated, stating it — or
  ``initial`` — resetting a
  carried value, as the property
  inherits, while
  ``inherit``/``unset`` state
  nothing and keep the enclosing
  value; a mark outside the
  fixed set, an empty or longer
  string, an odd count or a
  fifth pair, an unquoted mark,
  a keyword beside the marks,
  ``revert``, functional values,
  escapes, and vendor-prefixed
  spellings not read, and no
  shorthand read as resetting it)
  is shown the same way, as one
  ``quotes:<value>`` entry on the
  run and the one fixed
  ``quotes`` declaration those
  marks name, rebuilt from the
  marks alone — the value only
  governs the marks a ``<q>``
  shows, marks typed into the
  text itself are the text and
  no mark is invented by the
  reader, so where a passage
  holds no ``<q>``, it changes
  nothing shown.
  A stated CSS ``forced-color-adjust``
  (whether the browser may repaint
  a passage in the reader's forced
  colours — the high-contrast
  palette a reader chooses — or the
  book asks to keep its own colours
  there, as a colour-coded legend
  does; only ``auto`` or ``none``
  read, lowercase however the book
  cased it; inline or stylesheet
  class, same cascade; ``auto`` is
  the initial value and rides as
  stated, stating it — or
  ``initial`` — resetting a carried
  value, as the property inherits,
  while ``inherit``/``unset`` state
  nothing and keep the enclosing
  value; the newer
  ``preserve-parent-color``
  keyword, a keyword beside another
  or twice, ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not
  read, and no shorthand read as
  resetting it) is shown the same
  way, as one
  ``forced-color-adjust:<value>``
  entry on the run and the one
  fixed ``forced-color-adjust``
  declaration that keyword names —
  the value only governs repainting
  in a forced-colours mode, no
  colour invented by the reader
  beyond what the passage already
  states, so where no forced-
  colours mode is active, and in a
  browser without support for the
  property, it changes nothing
  shown.
  A stated CSS ``print-color-adjust``
  (whether the browser may adjust
  a passage's colors when printing
  or exporting to PDF to save ink,
  or the book asks for them
  exactly as stated there, as a
  color-coded legend does; only
  ``auto``, ``economy``, or
  ``exact`` read, lowercase
  however the book cased it;
  inline or stylesheet class, same
  cascade; ``auto`` is the initial
  value and rides as stated,
  stating it — or
  ``initial``/``unset`` — resetting
  a carried value, as the property
  does not inherit and rides only
  inside the element stating it,
  while ``inherit`` states nothing
  and keeps the enclosing value; a
  keyword beside another or twice,
  ``revert``, quoted and functional
  values, and vendor-prefixed
  spellings not read, and no
  shorthand read as resetting it)
  is shown the same way, as one
  ``print-color-adjust:<value>``
  entry on the run and the one
  fixed ``print-color-adjust``
  declaration that keyword names —
  the value only governs color
  adjustment when printing or
  exporting to PDF, no color
  invented by the reader beyond
  what the passage already states,
  and the reader's own print rules
  still force black text on a
  transparent background, which
  ``exact`` does not undo, so on
  screen, and in a browser without
  support for the property, it
  changes nothing shown.
  A stated CSS ``accent-color`` (the
  colour the book states for the form
  controls inside a passage — a
  checkbox, a radio button, a progress
  bar in a workbook or a form the book
  carries; only ``auto`` or one
  allowlisted colour read, an
  allowlisted named colour,
  ``currentcolor``, or a
  ``#rgb``/``#rrggbb`` hex value
  re-emitted as lowercase ``#rrggbb``,
  the same bounded subset the text and
  decoration colours are read in,
  lowercase however the book cased it;
  inline or stylesheet class, same
  cascade; ``auto`` is the initial
  value and rides as stated, stating
  it — or ``initial`` — resetting a
  carried colour, while
  ``inherit``/``unset`` state nothing
  and keep the enclosing value, as the
  property inherits; a colour beside
  another word or twice,
  ``transparent``, ``revert``, quoted
  and functional values, alpha hex
  forms, system colours, and
  vendor-prefixed spellings not read,
  and no shorthand read as resetting
  it) is shown the same way, as one
  ``accent-color:<value>`` entry on
  the run and the one fixed
  ``accent-color`` declaration that
  value names — the value only colours
  form controls and progress bars
  rendered inside the passage, no
  colour invented by the reader beyond
  what the book states, and the
  reader's own controls outside the
  passage unaffected, so where the
  passage holds no such control, and
  in a browser without support for the
  property, it changes nothing shown.
  A stated CSS ``color-scheme`` (which
  colour scheme the book states a
  passage is designed for — a dark
  panel, a light form, a passage
  supporting both; only one allowlisted
  value read, ``normal``, ``light``,
  ``dark``, ``light dark``, ``dark
  light``, ``only light``, or ``only
  dark``, lowercase however the book
  cased it, the words joined by one
  space however the book spaced them;
  inline or stylesheet class, same
  cascade; ``normal`` is the initial
  value and rides as stated, stating it
  — or ``initial`` — resetting a carried
  scheme, while ``inherit``/``unset``
  state nothing and keep the enclosing
  value, as the property inherits; a
  custom scheme name, ``only`` alone or
  beside both schemes, a scheme twice,
  ``normal`` beside another word,
  ``revert``, quoted and functional
  values, and vendor-prefixed spellings
  not read, and no shorthand read as
  resetting it) is shown the same way,
  as one ``color-scheme:<value>`` entry
  on the run and the one fixed
  ``color-scheme`` declaration that
  value names — the value only tells the
  browser which scheme to draw the
  browser-drawn parts inside the passage
  in, form controls and system colours,
  it does not itself recolour the book's
  text or background, no scheme invented
  by the reader beyond what the book
  states, and the reader's own controls
  and theme outside the passage
  unaffected, so where the passage holds
  no such part, and in a browser without
  support for the property, it changes
  nothing shown.
  A stated CSS ``caret-color`` (the
  colour the book states for the text
  cursor inside a passage — the blinking
  insertion point in a workbook answer
  field or a form the book carries; only
  ``auto`` or one allowlisted colour
  read, an allowlisted named colour,
  ``currentcolor``, or a
  ``#rgb``/``#rrggbb`` hex value
  re-emitted as lowercase ``#rrggbb``,
  the same bounded subset the text and
  decoration colours are read in,
  lowercase however the book cased it;
  inline or stylesheet class, same
  cascade; ``auto`` is the initial
  value and rides as stated, stating
  it — or ``initial`` — resetting a
  carried colour, while
  ``inherit``/``unset`` state nothing
  and keep the enclosing value, as the
  property inherits; a colour beside
  another word or twice,
  ``transparent``, ``revert``, quoted
  and functional values, alpha hex
  forms, system colours, and
  vendor-prefixed spellings not read,
  and no shorthand read as resetting
  it) is shown the same way, as one
  ``caret-color:<value>`` entry on
  the run and the one fixed
  ``caret-color`` declaration that
  value names — the value only colours
  the text cursor in editable fields
  rendered inside the passage, no
  colour invented by the reader beyond
  what the book states, and the
  reader's own fields outside the
  passage unaffected, so where the
  passage holds no editable field, and
  in a browser without support for the
  property, it changes nothing shown.
  A
  stated CSS ``letter-spacing`` of a positive length (the chapter heading
  tracked out by class; inline or stylesheet class, same
  cascade; ``normal`` or a non-positive length switches it off
  over inheritance; a unitless nonzero value is not a CSS
  length and is not read) is shown at one fixed spacing as
  ``spaced``, and a stated CSS ``word-spacing`` of a positive
  length (the title set with wide gaps between words) the same
  way as ``word-spaced`` at one fixed gap, each switching off
  without touching the other — the stated length itself is
  never kept. A stated relative CSS ``font-size`` (the chapter
  number set large by class, the footnote set small; inline or
  stylesheet class, same cascade; ``medium`` or a relative
  size at the surrounding size returns words to that size over
  inheritance and over a ``<small>`` tag; absolute lengths,
  unitless/negative/zero values, and the ``font`` shorthand
  are not read) is shown at one fixed step each way as
  ``large``/``small`` — the stated size itself is never kept.
  A stated CSS ``font-family`` whose first generic family is
  ``monospace``/``ui-monospace`` (the typewriter letter or
  terminal transcript set by class; inline or stylesheet
  class, same cascade; a stated family whose first generic
  is another kind, or ``initial``, switches it off over
  inheritance and over a ``<code>`` tag; a named family
  alone, a quoted ``"monospace"``, and the ``font`` shorthand
  are not read) is shown at the reader's own monospace as
  ``mono`` — only the generic word is read, no named font is
  ever kept. A stated CSS ``float`` of ``left``/``right`` (the
  drop cap opening a chapter, the pull quote or sidebar set
  beside the prose with the following text wrapping around
  it; inline or stylesheet class, same cascade; ``none``
  returns words an enclosing element floated to the flow, a
  stated side replacing an enclosing one; the logical
  ``inline-start``/``inline-end`` values and a float inside a
  table are not read) is shown at one fixed width as
  ``float-left``/``float-right`` — only the side is kept,
  never the stated width or margins. A stated CSS
  ``clear`` of ``left``/``right``/``both`` (the heading
  after a pull quote, the section after a floated sidebar,
  the empty ``.clear`` spacer between them; inline or
  stylesheet class, same cascade; ``none`` states no
  clearing; the logical ``inline-start``/``inline-end``
  values and a clear inside a table are not read) is
  carried as the allowlisted side word on the block, so it
  starts below the float instead of wrapping beside it.
  Clear does not inherit and the reader has no container
  box, so a container's clear is carried to its first text
  block and consumed there, and an empty spacer's to the
  next text block — no empty paragraph stands in the text
  for search or the cap to see; a clear with no text block
  after it in the chapter states nothing, and a clear on a
  table or scene break is carried past it to the next text
  block. A stated CSS
  ``break-before``/``break-after`` of ``page`` (the part
  title a book starts on a fresh page, the section after a
  part's end; the legacy ``page-break-before``/
  ``page-break-after`` of ``always`` read as the same
  property; inline or stylesheet class, same cascade;
  ``auto``/``avoid``/``none`` state no forced break; the
  page-side ``left``/``right``/``recto``/``verso`` values
  map to the same bit, which side of a spread not kept;
  the column/region values are not read, and neither is
  a break inside a table or on an inline element) is
  carried as one bit on the first text
  block after the break, shown as a real page break where
  the reader is paged or printed and one fixed gap in the
  continuous column. A container's ``break-before`` is
  carried to its first text block and consumed there, an
  empty spacer's to the next text block, and a
  ``break-after`` to the first text block after the
  element stating it — no empty paragraph stands in the
  text for search or the cap to see; a break before the
  chapter's first block or with no text block after it
  states nothing, and consecutive stated breaks are one
  break. A stated CSS ``break-inside`` of
  ``avoid``/``avoid-page``/``avoid-column`` (the stanza,
  figure, quotation, row group, or cell a book asks not
  to split across pages or columns; the legacy
  ``page-break-inside`` of ``avoid`` read as the same
  property; inline or stylesheet class, same cascade;
  ``auto`` resets a stylesheet value on the same
  element; ``avoid-region`` and a value on an inline
  element or on a block inside a cell are not read) is
  carried as the allowlisted word on the block, row,
  cell, or figure/section group, shown as the one fixed
  declaration it names where the reader is paged or
  printed. Break-inside does not inherit and the reader
  has no container box, so a container's value is
  carried to each block inside it and each block is
  kept whole, though a break between two blocks of a
  multi-block container can still fall there. A stated
  CSS ``orphans``/``widows`` count (the fewest lines of
  a paragraph a book asks to leave at a page's or
  column's foot or carry to its head; inline or
  stylesheet class, same cascade, each property
  cascading on its own) is carried as one allowlisted
  count from 1 to 10 on the block, row, cell, or
  figure/section group, shown as the one fixed
  declaration it names where the reader is paged or
  printed. Both properties inherit, so a container's
  or the chapter's html/body count holds for the
  blocks inside it until a nearer element states its
  own; the initial value 2 stamps nothing, so a
  stated ``2``/``initial`` resets an inherited count
  to the reader's own default and ``inherit``/``unset``
  keep the inherited one. Zero, a negative,
  fractional, huge, or non-integer count states
  nothing, and a value on an inline element or on a
  block inside a cell is not read. A stated CSS
  ``text-align-last`` (the last line of a justified
  paragraph centred, or a signature block's last
  line set at the end; inline or stylesheet class,
  same cascade as ``text-align``) is carried as one
  allowlisted word on the block, row, cell, or
  figure/section group, shown as the one fixed
  declaration it names. It inherits, so a
  container's or the chapter's html/body value holds
  for the blocks inside it until a nearer element
  states its own; the initial ``auto`` stamps
  nothing, so a stated ``auto``/``initial`` resets
  an inherited value to the reader's own last line
  and ``inherit``/``unset`` keep the inherited one.
  ``match-parent``, unknown, expression, and
  vendor-prefixed values state nothing, and a value
  on an inline element or on a block inside a cell
  is not read. A stated CSS
  ``width``/``max-width``/``min-width`` (the exact or
  narrow measure a book sets a poem, letter, or
  sidebar to, the least
  width a stanza asks for, or the whole chapter's
  measure stated on the body; inline or stylesheet
  class, same cascade, each property cascading on
  its own) is carried as one bounded canonical
  length on the block — lengths converted
  approximately to em and clamped, a width or
  maximum to 8–60em or 15–100% of the column, a
  minimum to 0–32em or 0–100%, the reader further
  capping a width or minimum at the column it sits
  in so it cannot
  force horizontal overflow — and shown as that one
  declaration. None of them inherits and the
  reader has no container box, so a container's
  measure is stamped on each text block inside
  it, combined with the block's own (the narrower
  width, the tighter maximum, the larger minimum,
  percentages reckoned
  nominally against the reader's column and not
  compounded through nesting); a stated
  ``none``/``auto``/``initial``/``unset`` inside a
  constrained container does not widen the block
  past it, and ``inherit`` takes the enclosing
  constraint. Negative, unitless, viewport-unit,
  intrinsic-keyword (``fit-content`` and kin), and
  functional values state nothing; the logical
  ``inline-size``/``max-inline-size``/
  ``min-inline-size`` spellings are read as this same
  width family in horizontal writing and as the height
  family in vertical writing (the element's own stated
  ``writing-mode``, else the inherited one), cascading
  with the physical name in declaration order and
  bounded by the family they name, and a value on an
  inline element, an
  image, a scene break, or inside a table is not
  read. A stated CSS
  ``height``/``max-height``/``min-height`` (the exact
  height a book sets a sidebar or title block to, the
  most height a boxed panel asks for, the least height
  a panel asks for; inline or stylesheet class, same
  cascade, each property cascading on its own) is
  carried as one bounded canonical length on the
  block — lengths converted approximately to em and
  clamped, an exact height to 2–40em or 10–100%, a
  maximum to 6–80em or 15–100%, a minimum to 0–24em
  or 0–100% — and shown capped against the viewport:
  a stated exact height as a floor the block may grow
  past (never clipped or spilled), either floor capped
  at 60% of the viewport height so no book forces a
  screenful of blank space, a stated maximum capped
  at 80% of the viewport height with scrolling inside
  the panel. None of them inherits and the reader has
  no container box, so a container's constraint is
  stamped on each text block inside it, combined with
  the block's own (the narrower height, the tighter
  maximum, the larger minimum, percentages reckoned
  nominally against a 40em container height and not
  compounded through nesting); a stated
  ``none``/``auto``/``initial``/``unset`` inside a
  constrained container does not free the block from
  it, and ``inherit`` takes the enclosing constraint.
  Negative, unitless, viewport-unit, intrinsic-keyword
  (``fit-content`` and kin), and functional values
  state nothing; the logical ``block-size``/
  ``max-block-size``/``min-block-size`` spellings are
  read as this same height family in horizontal
  writing and as the width family in vertical writing,
  the same way, and a value on an inline element, an
  image, a scene break, or inside a table is not
  read. Multi-column
  layout done (2026-12-14): a stated CSS ``column-count``
  of 2, 3, or 4 (a stated 5-12 clamped to 4),
  ``column-width`` bucketed to a few fixed em steps, and
  the ``columns`` shorthand stating both (inline or
  stylesheet class, same cascade, each longhand
  cascading on its own, the shorthand resetting the
  longhand it omits), with a stated ``column-rule``
  between the columns (or its width/style/color
  longhands, the shorthand resetting the ones it
  omits) kept as a style at a bucketed
  ``thin``/``medium``/``thick`` width in the same kind
  and drawn in the reader's own text color — the
  stated color and length never kept, ``none``/
  ``hidden``, a zero width, or a transparent color
  showing no rule, and a rule stated without columns
  on the same element showing nothing, with a stated
  ``column-gap`` (or the column component of the
  ``gap`` shorthand) bucketed to a few fixed em steps
  and clamped in the same kind — ``normal`` the
  one-em step, a stated percentage reckoned against
  a nominal container width, the stated length never
  kept, a gap stated without columns showing
  nothing — and a stated ``column-span: all`` kept
  as the kind ``span``, so the heading or figure a
  book sets across every column reads at the full
  width between the column boxes it interrupts, a
  stated ``none`` resetting a stylesheet ``all`` on
  the same element — keep the
  reference work, newspaper,
  or index a book sets in columns in columns:
  consecutive blocks of one stated kind are shown inside
  one fixed multi-column box at the stated gap (the
  reader's two-em default when none is stated) and a
  least column width, so a narrow screen gives way to
  fewer, wider columns instead of squeezing. Column
  properties do not inherit — they apply to the block
  container, and the reader has no container box, so a
  container's kind is stamped on each block it holds,
  the innermost stated container winning and a nested
  ``1``/``auto`` not undoing an enclosing container's
  columns; a figure's or section's own kind is stamped
  on its blocks, a container around it stamps the group,
  and a cell's own kind rides the cell. A stated
  ``1``/``auto`` resets a stylesheet value on the same
  element; huge, negative, fractional, percentage,
  expression, url, and vendor-prefixed values, a value
  on an inline element, a row or row group, a block
  inside a cell, or the chapter's html/body are not
  read, and neither is a span stated on a cell, and
  no CSS text reaches the page. A stated
  CSS ``line-height`` (verse set close by class, a
  large-print chapter set open; inline or stylesheet class,
  same cascade; inherited from the html/body or a container,
  a stated ``normal`` or ordinary leading switching it off;
  absolute lengths, zero/negative values, and the ``font``
  shorthand not read) is kept as ``tight``/``loose`` on the
  block and shown at one fixed leading each way — the stated
  value itself is never kept. A stated block inset (a
  quotation, letter, or verse stanza set in from the margin
  by class, ``.quote { margin-left: 2em; margin-right: 2em; }``;
  a stated positive ``margin``/``padding`` on the inline
  sides, longhands and the ``margin``/``padding``/
  ``margin-inline``/``padding-inline`` shorthands expanded in
  declaration order, inline or stylesheet class, same
  cascade, the logical sides resolved against the block's
  stated direction) is kept as ``left``/``right``/``both`` on
  the block and shown at one fixed inset each way — the
  stated length itself is never kept. An inset does not
  inherit, but a container's margin shifts everything inside
  it, so a block carries the union of its containers' and
  its own insets and a stated zero inside an inset container
  does not pull it back to the margin; ``auto`` (centering
  against a width this reader does not read), ``calc()``, a
  unitless nonzero value, a negative padding, and an inset
  on an inline element, a table, or a cell are not read.
  The vertical sides of the same declarations are read
  too: a stated ``margin-top``/``margin-bottom`` (the gap
  before a section heading or after a verse stanza) and
  ``padding-top``/``padding-bottom`` (the breathing room
  inside a boxed aside), the logical
  ``margin-block-start``/``margin-block-end`` and
  ``padding-block-start``/``padding-block-end`` spellings
  as the top/bottom they name, and the ``margin``/
  ``padding`` and ``margin-block``/``padding-block``
  shorthands expanded in declaration order beside the
  inline sides, inline or stylesheet class, same
  cascade, each side kept as one bounded canonical
  length (a margin clamped to 0–6em or 0–20%, a padding
  to 0–4em or 0–15%) and shown at that length, never the
  book's CSS text. None of them inherits: a container's
  top spacing is stamped on the first text block inside
  it and its bottom spacing on the last — not on every
  block — combined with that block's own (the larger
  margin, as adjoining margins collapse; padding summed,
  capped), and the html/body spacing lands only before
  the first and after the last block. A stated zero,
  ``auto``, ``initial``, or ``unset`` resets its side to
  the reader's own spacing, winning its cascade, and
  ``inherit`` takes the enclosing container's spacing
  where that is stamped; a negative margin states no
  pull-up and resets the same way, a negative padding,
  ``calc()``/``var()``/``url()``, a viewport unit, a
  unitless nonzero value, and a value on an inline
  element, an image, a scene break, or inside a table
  are not read.
  A stated block shading (a sidebar, pull quote, or warning
  box set apart by a wash of color by class,
  ``.sidebar { background: #eee; }``; a stated
  ``background-color`` or a color/gradient in the
  ``background`` shorthand, which resets the color in
  declaration order, inline or stylesheet class, same
  cascade) is kept as one bit on the block and shown at one
  fixed shading — the stated color itself is never kept. A
  transparent, near-white, or almost-no-alpha wash is
  stated, not absent, and overrides a stylesheet shading;
  shading does not inherit, but a container's background
  shows behind everything inside it, so a block carries its
  containers' shading and a stated transparent inside a
  shaded container does not unshade it; the html/body page
  color, an image-only background, ``var()``, an
  unrecognized color word, and a wash on an inline element,
  a table, or a cell are not read.
  A stated block border (a sidebar, warning box, or pull
  quote set apart by a rule by class,
  ``.sidebar { border: 1px solid #999; }``, or a quotation
  ruled down one side; a stated ``border`` or its
  side/component longhands, inline or stylesheet class,
  same cascade) is kept as one bit on the block and shown
  as one fixed border — the stated width, style, color,
  and side themselves are never kept. A stated
  ``none``/``hidden`` style, zero width, or transparent
  color is stated, not absent, and overrides a stylesheet
  border, and a shorthand resets the components it does
  not state; a border does not inherit, but a container's
  box encloses everything inside it, so a block carries
  its containers' border (shown around each block, the
  reader having no container box to draw it on) and a
  stated ``border: none`` inside a bordered container does
  not remove the container's rule; the html/body page
  frame, images, ``var()``, an unrecognized token,
  and a border on an inline element, a table, or a cell
  are not read. A stated ``border-radius``, its four
  physical corner longhands, and its four logical
  corner longhands (``border-start-start-radius`` and
  kin, resolved to the physical corner the element's
  writing mode and direction give it — top-left in
  horizontal left-to-right text, top-right
  right-to-left or in ``vertical-rl`` — and cascading
  against that corner's physical name and the
  shorthand as one property, declaration order within
  a block or rule and specificity/source order between
  rules deciding between the two names) ride beside
  the border: each corner
  clamped to 0–3em or 0–50% per axis, the shorthand's
  one-to-four values and the slash form's elliptical
  corners expanded as CSS states them, corners
  cascading on their own in declaration order, a
  container's radius stamped on each block inside it
  combined by the rounder corner, a stated
  zero/``initial``/``unset`` resetting square and
  ``inherit`` taking the container's; a negative,
  unitless, functional, or viewport-unit value and a
  radius on the page frame, an inline element, a
  table, or a cell state nothing. A stated
  ``box-shadow`` rides beside them: one to three
  shadows read inline and from stylesheets under the
  same cascade, each reduced to bounded canonical
  lengths (offsets clamped to ±2em, blur to 0–2em,
  spread to ±1em) with an optional ``inset`` and an
  optional bounded colour, a container's shadow
  stamped on each block inside it with the nearest
  stated shadow winning whole, a stated
  ``none``/``initial``/``unset`` resetting it away
  and ``inherit`` taking the container's; a negative
  blur, a unitless nonzero length, a percentage, a
  functional or viewport-unit value, a fourth
  shadow, and a shadow on the page frame, an inline
  element, a table, or a cell state nothing. A stated
  ``outline`` rides beside them: the shorthand and its
  ``outline-width``/``outline-style``/
  ``outline-color`` longhands, with
  ``outline-offset`` beside them, read inline and from
  stylesheets under the same cascade, each component
  cascading on its own in declaration order — the
  shorthand resetting the components it omits and
  naming no offset — and reduced to a bounded
  canonical form (a ``thin``/``medium``/``thick``
  width or a length clamped to 0–0.5em, an
  allowlisted style, a bounded colour, an offset
  clamped to ±1em), a container's outline stamped on
  each block inside it with the nearest stated
  visible outline winning whole with its offset, a
  ``none`` style, a zero width, or a stated
  ``initial``/``unset`` resetting it away while
  winning its cascade and ``inherit`` taking the
  container's; a negative or unitless nonzero width,
  a percentage, a functional or viewport-unit value,
  an ``auto``/``invert`` style or colour, one invalid
  component, and an outline on the page frame, an
  inline element, a table, or a cell state nothing. A stated
  ``text-shadow`` rides beside them: one to three
  shadows read inline and from stylesheets under the
  same cascade, each reduced to bounded canonical
  lengths (offsets clamped to ±2em, blur to 0–2em;
  no spread and no ``inset``, either invalidating
  the declaration) with an optional bounded colour,
  a container's shadow stamped on each block inside
  it with the nearest stated shadow winning whole —
  how the property's inheritance reaches the words
  here, the shadow riding at block level as the box
  shadow does — a stated ``none``/``initial``/
  ``unset`` resetting it away and ``inherit`` taking
  the container's; a negative blur, a unitless
  nonzero length, a percentage, a functional or
  viewport-unit value, a fourth shadow, and a shadow
  on the page frame, an inline element, a table, or
  a cell state nothing, and printing stays
  shadowless. A stated
  ``filter`` rides beside them: one to three
  functions read inline and from stylesheets under
  the same cascade, each reduced to a bounded
  canonical form (``blur`` clamped to 0–0.5em,
  ``brightness``/``contrast``/``saturate`` to 0–2,
  ``grayscale``/``sepia``/``invert``/``opacity`` to
  0–1, ``hue-rotate`` to ±360deg, a percentage
  re-emitted as the number it means;
  ``drop-shadow()``, ``url()``, and any other
  function invalidating the declaration), a
  container's filter stamped on each block inside
  it with the nearest stated filter winning whole
  — the filter riding at block level as the
  shadows do — a stated ``none``/``initial``/
  ``unset`` resetting it away and ``inherit``
  taking the container's; a negative amount where
  CSS forbids one, a unitless blur, a functional
  or viewport-unit argument, a fourth function,
  and a filter on the page frame, an inline
  element, an image, a table, or a cell state
  nothing, and printing stays unfiltered. A stated
  ``transform`` rides beside them: one to three flat
  functions read inline and from stylesheets under
  the same cascade, each reduced to a bounded
  canonical form (``rotate`` clamped to ±45deg,
  ``scale`` to 0.5–2 with a stated equal pair
  re-emitted as the one factor it means,
  ``translate`` to ±2em in em-converted lengths;
  ``matrix()``, ``skew()``, ``perspective()``, the
  three-dimensional functions, ``url()``, ``var()``,
  ``calc()``, and any other function invalidating
  the declaration), a container's transform stamped
  on each block inside it with the nearest stated
  transform winning whole — the transform riding at
  block level as the filter does — a stated
  ``none``/``initial``/``unset`` resetting it away
  and ``inherit`` taking the container's; a
  non-degree angle, a percentage scale or length, a
  unitless nonzero length, a functional or
  viewport-unit argument, a fourth function, and a
  transform on the page frame, an inline element,
  an image, a table, or a cell state nothing, and
  printing stays untilted.
  A stated ``mix-blend-mode`` rides beside them: one
  canonical keyword from the fifteen blending keywords
  (``multiply``, ``screen``, ``overlay``, ``darken``,
  ``lighten``, ``color-dodge``, ``color-burn``,
  ``hard-light``, ``soft-light``, ``difference``,
  ``exclusion``, ``hue``, ``saturation``, ``color``, and
  ``luminosity``) read inline and from stylesheets under
  the same cascade, a container's blend mode stamped on
  each block inside it with the nearest stated blend mode
  winning whole — the blend mode riding at block level as
  the transform does — a stated
  ``normal``/``initial``/``unset`` resetting it away and
  ``inherit`` taking the container's; ``none`` is not a
  value of this property, so it states nothing, and the
  newer compositing keywords, ``url()``, ``var()``,
  ``calc()``, any other value, and a blend mode on the
  page frame, an inline element, an image, a table, or a
  cell state nothing either; the blend is against whatever
  the reader shows beneath the block, so a book's backdrop
  is not reproduced exactly, and printing stays unblended.
  A stated ``background-blend-mode`` rides beside them: one
  canonical comma-separated list of one to three keywords
  (the fifteen blending keywords, with ``normal`` allowed
  per layer beside blended ones) read inline and from
  stylesheets under the same cascade, a container's
  background blend mode stamped on each block inside it
  with the nearest stated list winning whole — the
  background blend mode riding at block level as the blend
  mode does — a stated all-``normal`` list/``initial``/
  ``unset`` resetting it away and ``inherit`` taking the
  container's; ``none`` is not a value of this property, so
  it states nothing, and the newer compositing keywords,
  ``url()``, ``var()``, ``calc()``, an empty layer, a fourth
  layer, any other value, and a background blend mode on
  the page frame, an inline element, an image, a table, or
  a cell state nothing either, one invalid layer
  invalidating the whole declaration; the blend only shows
  where the book also states layered backgrounds the reader
  carries, and printing stays unblended.
  A stated ``isolation`` rides beside them: the one
  canonical keyword ``isolate`` (the only visible stated
  value, the stacking group a book wraps around a blended
  note box so its descendants blend only with each other)
  read inline and from stylesheets under the same cascade,
  a container's isolation stamped on each block inside it
  with the nearest stated isolation winning whole — the
  isolation riding at block level as the blend modes do —
  a stated ``auto``/``initial``/``unset`` resetting it away
  and ``inherit`` taking the container's; ``none`` is not a
  value of this property, so it states nothing, and
  ``url()``, ``var()``, ``calc()``, any other value, and an
  isolation on the page frame, an inline element, an image,
  a table, or a cell state nothing either; the group only
  shows where descendants blend or stack against each
  other, so an isolation on a plain block changes nothing
  visible, and printing stays ungrouped.
  A stated ``overflow`` rides beside it, with its
  ``overflow-x``/``overflow-y`` longhands: one canonical
  keyword, or two — the horizontal and vertical keywords,
  each ``visible``/``hidden``/``clip``/``scroll``/``auto``,
  two equal keywords riding as the one they name (the
  clipped note box a book bounds so its contents do not
  spill, the scrolling panel it lets the reader move
  through) read inline and from stylesheets under the same
  cascade as one property family — the shorthand stating
  both axes, a longhand its one axis, the other keeping
  its initial ``visible`` where nothing states it,
  declaration order, specificity, source order, and
  ``!important`` deciding each axis under either name — a
  container's overflow stamped on each block inside it with
  the nearest stated overflow winning whole — the overflow
  riding at block level as the isolation does — a stated
  all-``visible``/``initial``/``unset`` resetting it away, a
  longhand reset winning its axis beside the other axis's
  keyword, and ``inherit`` taking the container's, a
  longhand ``inherit`` only its axis of it; ``none`` is not
  a value of this property, so it states nothing, and
  ``url()``, ``var()``, ``calc()``, more than two keywords
  in the shorthand, more than one in a longhand, any other
  value, and an overflow on the page frame, an inline
  element, an image, a table, or a cell state nothing
  either; a stated ``hidden``/``clip`` can hide text
  visually where the box bounds it, but the words stay in
  the page and in search, a stated ``visible`` axis beside
  a stated other axis rides as stated with the browser's
  computed-value adjustment of such a pair not modeled, and
  printing resets it. Overflow longhands done
  (2026-12-15, `tests/test_epub_css_overflow_longhands.py`):
  the ``overflow-x``/``overflow-y`` longhands the shorthand
  slice left unread now cascade with it axis by axis, in
  the XHTML and HTML-fallback paths alike.
  A stated ``scroll-behavior`` rides beside it: the one
  canonical keyword ``smooth`` (the only stated value
  that changes anything, the scrolling panel a book asks
  to glide to a linked passage inside it instead of
  jumping) read inline and from stylesheets under the
  same cascade, a container's scroll behaviour stamped
  on each block inside it with the nearest stated scroll
  behaviour winning whole — the scroll behaviour riding
  at block level as the isolation does — a stated
  ``auto``/``initial``/``unset`` resetting it away and
  ``inherit`` taking the container's; ``none`` is not a
  value of this property, so it states nothing, and
  ``url()``, ``var()``, ``calc()``, any other value, and
  a scroll behaviour on the page frame, an inline
  element, an image, a table, or a cell state nothing
  either; the glide only shows where the block is a
  scroll container — a stated ``overflow: scroll`` or
  ``auto`` whose contents exceed its box — so a scroll
  behaviour on a plain block changes nothing visible, a
  reader's reduced-motion preference stays the browser's
  and the user's setting, not modeled or overridden, and
  printing resets it.
  A stated ``overscroll-behavior`` rides beside it, with
  its ``overscroll-behavior-x``/``overscroll-behavior-y``
  longhands: the canonical keyword or pair — each axis
  ``auto``, ``contain``, or ``none``, the scrolling panel
  a book asks to keep its scroll to itself at its edge
  instead of chaining the gesture to the page around it —
  read inline and from stylesheets as one property family
  under the same cascade, each axis on its own, a
  container's overscroll behaviour stamped on each block
  inside it with the nearest stated overscroll behaviour
  winning whole — the overscroll behaviour riding at
  block level as the isolation does — a stated all-``auto``
  value, ``initial``, or ``unset`` resetting it away, a
  longhand reset winning its axis beside the other axis's
  keyword, and ``inherit`` taking the container's, a
  longhand ``inherit`` only its axis of it; ``smooth`` is
  not a value of this property, so it states nothing, and
  ``url()``, ``var()``, ``calc()``, more than two keywords
  in the shorthand, more than one in a longhand, any other
  value, and an overscroll behaviour on the page frame, an
  inline element, an image, a table, or a cell state
  nothing either; the containment only shows where the
  block is a scroll container — a stated ``overflow:
  scroll`` or ``auto`` whose contents exceed its box — so
  an overscroll behaviour on a plain block changes nothing
  visible, and printing resets it.
  A stated ``scroll-snap-type`` rides beside it:
  the canonical axis-and-strictness pair — ``x``,
  ``y``, ``both``, ``block``, or ``inline`` with
  ``mandatory`` or ``proximity`` always beside it,
  a bare axis riding with the ``proximity`` it
  states, the scrolling panel or carousel a book
  asks to settle on its snap positions instead of
  stopping between them — read inline and from
  stylesheets under the same cascade, a container's
  scroll snap type stamped on each block inside it
  with the nearest stated scroll snap type winning
  whole — the scroll snap type riding at block
  level as the isolation does — a stated ``none``,
  ``initial``, or ``unset`` resetting it away, and
  ``inherit`` taking the container's; a strictness
  alone, an axis twice, a strictness before its
  axis, ``none`` beside a strictness, more than two
  keywords, ``revert``, ``url()``, ``var()``,
  ``calc()``, any other value, and a scroll snap
  type on the page frame, an inline element, an
  image, a table, or a cell state nothing either;
  the snap positions of its contents are read
  beside it (``scroll-snap-align``,
  ``scroll-snap-stop``, ``scroll-margin``, and
  ``scroll-padding`` below; their kin are not)
  — so the snapping only shows
  where the block is a scroll container — a stated
  ``overflow: scroll`` or ``auto`` whose contents
  exceed its box — so a scroll snap type on a plain
  block changes nothing visible, and printing
  resets it.
  A stated ``scroll-snap-align`` rides beside it:
  the canonical keyword or keyword pair —
  ``start``, ``end``, or ``center`` once for both
  axes or twice for the block axis then the
  inline axis, ``none`` allowed beside a stated
  alignment for the axis that snaps nowhere,
  where a panel or page inside a snapping
  carousel asks the scroll to settle — read
  inline and from stylesheets under the same
  cascade, a container's alignment stamped on
  each block inside it with the nearest stated
  alignment winning whole — the alignment riding
  at block level as the scroll snap type does —
  a stated ``none``, ``initial``, or ``unset``
  resetting it away, and ``inherit`` taking the
  container's; more than two keywords,
  ``revert``, ``url()``, ``var()``, ``calc()``,
  any other value, and an alignment on the page
  frame, an inline element, an image, a table,
  or a cell state nothing either; the alignment
  only shows where the block sits inside a
  scroll container that states a scroll snap
  type, so an alignment on a plain block changes
  nothing visible, and printing resets it.
  A stated ``scroll-snap-stop`` rides beside it:
  the canonical keyword ``always``, where a panel
  or page inside a snapping carousel asks a fast
  flick to stop at it instead of skipping over
  it — read inline and from stylesheets under
  the same cascade, a container's stop stamped
  on each block inside it with the nearest
  stated stop winning whole — the stop riding at
  block level as the scroll snap alignment does
  — a stated ``normal`` (the initial value),
  ``initial``, or ``unset`` resetting it away,
  and ``inherit`` taking the container's;
  ``none``, more than one keyword, ``revert``,
  ``url()``, ``var()``, ``calc()``, any other
  value, and a stop on the page frame, an inline
  element, an image, a table, or a cell state
  nothing either; the stop only shows where the
  block sits inside a scroll container that
  states a scroll snap type and the block states
  a scroll snap alignment, so a stop on a plain
  block changes nothing visible, and printing
  resets it.
  A stated ``scroll-margin`` and its
  ``scroll-margin-top``/``-right``/``-bottom``/
  ``-left`` longhands ride beside it:
  one to four canonical lengths in em, each
  clamped to 0–6em and collapsed as CSS
  collapses the shorthand, where a panel, page,
  or anchored heading asks to keep clear space
  around itself when it is scrolled or snapped
  into view instead of landing flush against
  the edge of its scroll container or under a
  fixed header — read inline and from
  stylesheets under the same cascade, each side
  cascading on its own — the shorthand stating
  all four sides, a longhand its one side, the
  other sides keeping their initial zero where
  nothing states them, declaration order and
  ``!important`` deciding per side — a
  container's margin stamped on each block
  inside it with the nearest stated margin
  winning whole — the margin riding at block
  level as the scroll snap stop does — a stated
  all-zero margin (the initial value),
  ``initial``, or ``unset`` resetting it away,
  a longhand reset winning its side beside the
  other sides' stated lengths, and ``inherit``
  taking the container's, a longhand's only its
  side of it; a percentage component (not a
  scroll margin value in CSS), a negative or
  unitless nonzero length, more than four
  components, a keyword component, ``auto``,
  ``none``, ``revert``, ``url()``, ``var()``,
  ``calc()``, any other value, and a margin on
  the page frame, an inline element, an image,
  a table, or a cell state nothing either, and
  more than one component in a longhand states
  nothing the same way; the margin only shows
  where the
  block is scrolled or snapped into view, so a margin
  on a plain block changes nothing visible at
  rest, and printing resets it.
  A stated ``scroll-padding`` and its
  ``scroll-padding-top``/``-right``/``-bottom``/
  ``-left`` longhands ride beside it:
  one to four canonical components collapsed as
  CSS collapses the shorthand — lengths in em
  each clamped to 0–6em, percentages kept as a
  percentage of the scroll container each
  clamped to 0–100%, an ``auto`` side beside
  stated sides collapsing to the zero it asks
  for — where a scrolling panel or carousel
  asks to keep clear space inside its own edges
  when its contents are scrolled or snapped
  into view instead of landing flush against
  the edge or under a fixed header inside the
  panel — read inline and from stylesheets
  under the same cascade, each side cascading
  on its own (the shorthand stating all four
  sides, a longhand its one side, the other
  sides keeping their initial ``auto`` where
  nothing states them, declaration order and
  ``!important`` deciding per side), a
  container's padding
  stamped on each block inside it with the
  nearest stated padding winning whole — the
  padding riding at block level as the scroll
  margin does — a stated all-``auto`` or
  all-zero padding (the initial value),
  ``initial``, or ``unset`` resetting it away,
  a longhand reset winning its side beside the
  other sides' stated components, and
  ``inherit`` — the shorthand's or one
  longhand's — taking the container's padding,
  or that side of it; a
  negative or unitless nonzero component, more
  than four components, any other keyword
  component, ``none``, ``revert``, ``url()``,
  ``var()``, ``calc()``, any other value, and a
  padding on the page frame, an inline element,
  an image, a table, or a cell state nothing
  either, and more than one component in a
  longhand states nothing the same way; the
  padding only
  shows where the block is itself a scroll
  container and its contents are scrolled or
  snapped into view, so a padding on a plain
  block changes nothing visible at rest, and
  printing resets it.
  A stated ``scrollbar-width`` rides beside it:
  the canonical keyword ``thin`` or ``none`` —
  how wide a scrolling panel or code block
  asks its scrollbar to be, a slim bar or
  none at all where the book hides it — read
  inline and from stylesheets under the same
  cascade, a container's width stamped on
  each block inside it with the nearest
  stated width winning whole — the width
  riding at block level as the scroll
  padding does — a stated ``auto`` (the
  initial value) or ``initial`` resetting it
  away, and ``inherit`` — or ``unset``,
  which states the same for an inherited
  property — taking the container's width; a
  length, more than one keyword, ``revert``,
  ``url()``, ``var()``, ``calc()``, any other
  value, and a width on the page frame, an
  inline element, an image, a table, or a
  cell state nothing either; the width only
  shows where the block is itself a scroll
  container, a stated ``overflow: scroll``
  or ``auto`` whose contents exceed its box,
  so a width on a plain block changes
  nothing visible and ``none`` hides the bar
  only there, never the words, and printing
  resets it.
  A stated ``scrollbar-color`` rides beside
  the width: two canonical colours (thumb
  then track — allowlisted named,
  ``transparent``, ``currentcolor``, or
  lowercase ``#rrggbb``) read inline and
  from stylesheets under the same cascade,
  a container's pair stamped on each block
  inside it with the nearest stated pair
  winning whole, a stated ``auto`` (the
  initial value) or ``initial`` resetting
  it away, and ``inherit``/``unset`` taking
  the container's pair; one or three
  colours, functional/system colours, alpha
  hex, ``revert``, any other value, and
  colours on the page frame, an inline
  element, an image, a table, or a cell
  state nothing either; the colours only
  show where the block is itself a scroll
  container, so colours on a plain block
  change nothing visible and never hide the
  words, and printing resets them.
  A stated ``scrollbar-gutter`` rides beside
  the colours: the canonical ``stable`` or
  ``stable both-edges`` — the reserved
  scrollbar space a scrolling panel or code
  block asks for, so its words do not shift
  when the bar appears — read inline and
  from stylesheets under the same cascade,
  a container's gutter stamped on each
  block inside it with the nearest stated
  gutter winning whole, although the
  property does not inherit in a browser
  (the gutter riding at block level as the
  overflow does), a stated ``auto`` (the
  initial value), ``initial``, or ``unset``
  resetting it away, and ``inherit``
  taking the container's gutter;
  ``both-edges`` alone, ``stable`` twice,
  ``auto`` beside another keyword, a
  length, ``revert``, ``url()``, ``var()``,
  ``calc()``, any other value, and a gutter
  on the page frame, an inline element, an
  image, a table, or a cell state nothing
  either; the gutter only shows where the
  block is itself a scroll container, a
  stated ``overflow: scroll`` or ``auto``
  whose contents exceed its box, so a
  gutter on a plain block changes nothing
  visible and it only ever reserves space
  beside the words, never hides them, and
  printing resets it.
  A stated ``cursor`` rides beside the
  gutter: the canonical keyword — the
  pointer shape over an interactive panel
  or figure, the pointing hand, the
  ``zoom-in`` magnifier, the ``help``
  question mark — read inline and from
  stylesheets under the same cascade, a
  container's pointer stamped on each
  block inside it with the nearest stated
  pointer winning whole, as the property
  inherits in a browser, a stated ``auto``
  (the initial value) or ``initial``
  resetting it away, and ``inherit`` or
  ``unset`` taking the container's
  pointer; a custom cursor image
  ``url(...)`` with or without a fallback
  keyword, two keywords, a length,
  ``revert``, ``var()``, ``calc()``, any
  other value, and a pointer on the page
  frame, an inline element, an image, a
  table, or a cell state nothing either
  and fetch nothing; the pointer only
  changes its shape over the words, never
  hides or moves them, and printing
  resets it.
  A stated ``user-select`` rides beside the
  pointer: the canonical keyword — whether
  the reader may select a block's words at
  all, ``none`` over a control label,
  ``all`` where one click takes a whole
  code line, ``contain`` where a selection
  stays inside the block, ``text`` where
  the book insists its words stay
  selectable — read inline and from
  stylesheets under the same cascade, a
  container's selection stamped on each
  block inside it with the nearest stated
  selection winning whole, although the
  property does not inherit in a browser,
  since its ``auto`` value still resolves
  against a ``none`` or ``all`` parent, a
  stated ``auto`` (the initial value),
  ``initial``, or ``unset`` resetting it
  away — ``unset`` stating the initial
  value for a property that does not
  inherit — ``inherit`` taking the
  container's selection, and a block's own
  ``text`` escaping a ``none`` container
  whole; a ``url()``, two keywords, a
  length, ``revert``, ``var()``,
  ``calc()``, a vendor-prefixed spelling,
  any other value, and a selection on the
  page frame, an inline element, an image,
  a table, or a cell state nothing either
  and fetch nothing; a stated ``none``
  only stops the words being selected in
  the reader — they stay on the page and
  in search, and the reader's own controls
  outside the block are unaffected — and
  printing resets it to ``auto`` so
  printed words stay selectable and
  copyable.
  A stated ``touch-action`` rides beside
  the selection: its canonical form —
  which gestures the browser itself
  handles over a block and which are left
  to the page, ``none`` over a panel that
  handles its own dragging,
  ``manipulation`` where panning and
  pinch-zoom stay but double-tap zoom
  goes, ``pan-x``/``pan-y`` and their
  one-direction kin where only one axis
  scrolls, ``pinch-zoom`` where only the
  pinch zooms — read inline and from
  stylesheets under the same cascade,
  ``auto``, ``none``, and
  ``manipulation`` each standing alone,
  the pan and pinch keywords combining
  with at most one x pan and one y pan
  beside an optional ``pinch-zoom`` and
  riding in canonical order, a
  container's touch action stamped on
  each block inside it with the nearest
  stated value winning whole, although
  the property does not inherit in a
  browser, a stated ``auto`` (the initial
  value), ``initial``, or ``unset``
  resetting it away — ``unset`` stating
  the initial value for a property that
  does not inherit — ``inherit`` taking
  the container's touch action, and a
  block's own value escaping a ``none``
  container whole; a ``url()``, a
  duplicate or conflicting pan such as
  ``pan-x pan-left``, a standalone
  keyword beside another, a length,
  ``revert``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other
  value, and a touch action on the page
  frame, an inline element, an image, a
  table, or a cell state nothing either
  and fetch nothing; a stated ``none``
  only changes which gestures the browser
  handles over that block in the reader —
  the words stay on the page and in
  search, and the reader's own controls
  outside the block are unaffected — and
  printing resets it to ``auto``.
  A stated ``font-feature-settings`` rides
  beside the touch action: its canonical form —
  the low-level OpenType switches a book flips
  in the font itself, ``"smcp"`` small capitals
  for a chapter opening, ``"onum"`` old-style
  figures in prose, ``"tnum"`` tabular figures
  in a column of numbers, ``"frac"`` fractions,
  ``"liga"``/``"kern"`` ligatures and kerning on
  or off — read inline and from stylesheets
  under the same cascade, at most sixteen
  settings, each a quoted four-character tag of
  ASCII letters and digits, lowercased, beside
  the integer it is set to (a bare tag or ``on``
  is 1, ``off`` is 0, a stated integer from 0 to
  100 rides as stated), sorted by tag with a
  repeated tag keeping its last stated value, a
  container's settings stamped on each block
  inside it with the nearest stated list winning
  whole, the property inheriting in a browser, a
  stated ``normal`` (the initial value) or
  ``initial`` resetting them away,
  ``inherit``/``unset`` taking the container's
  settings — ``unset`` stating the inherited
  value for a property that inherits — and a
  block's own list escaping the container's
  whole; an unquoted or wrong-length tag, an
  empty list or trailing comma, a negative,
  fractional, or over-100 number, more than
  sixteen settings, ``url()``, ``revert``,
  ``var()``, ``calc()``, a vendor-prefixed
  spelling, any other value, and settings on the
  page frame, an inline element, an image, a
  table, or a cell state nothing either and
  fetch nothing; the settings only change which
  glyphs the reader's font shows for that block
  — the words stay on the page and in search,
  and the reader's own controls outside the
  block are unaffected — and printing resets
  them to ``normal``.
  A stated ``font-variation-settings`` rides
  beside the feature settings: its canonical form —
  the named axes of a variable font a book sets
  for a passage, ``"wght"`` weight, ``"wdth"``
  width, ``"opsz"`` optical size, ``"slnt"``
  slant, or a custom axis such as ``"GRAD"``
  grade — read inline and from stylesheets
  under the same cascade, at most sixteen
  axes, each a quoted four-character tag of
  printable ASCII with its case preserved (a
  registered axis is lowercase, a custom one
  uppercase, and the two are different axes)
  beside the finite number it is set to,
  bounded to -10000 to 10000 and written
  plainly with no exponent and no trailing
  zeros, sorted by tag with a repeated tag
  keeping its last stated value, a
  container's settings stamped on each block
  inside it with the nearest stated list winning
  whole, a stated ``normal`` (the initial value),
  ``initial``, or ``unset`` resetting them away,
  ``inherit`` taking the container's
  settings, and a block's own list escaping the
  container's whole; an unquoted or wrong-length
  tag, a tag carrying a quote, a backslash, or a
  control character, a missing, non-finite, or
  out-of-bounds number, an empty list or trailing
  comma, more than sixteen axes, ``url()``,
  ``revert``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other value, and
  settings on the page frame, an inline element,
  an image, a table, or a cell state nothing
  either and fetch nothing; the settings only
  change which glyphs the reader's font shows
  for that block — the words stay on the page
  and in search, and the reader's own controls
  outside the block are unaffected — and
  printing resets them to ``normal``.
  A stated ``font-language-override`` rides
  beside the variation settings: its canonical
  form — the OpenType language system a book
  asks the font to use for a passage instead of
  the one its language would pick, ``"TRK"`` so
  a Turkish passage gets its dotted and dotless
  i forms, ``"SRB"`` for Serbian Cyrillic letter
  shapes, ``"AZE"`` for Azerbaijani — read
  inline and from stylesheets under the same
  cascade, one quoted tag of one to eight ASCII
  letters and digits, uppercased however the
  book cased it (registered OpenType language
  tags are uppercase) with the padding spaces a
  registered tag is stated with (``"TRK "``)
  trimmed away, a container's override stamped
  on each block inside it with the nearest
  stated tag winning whole, a stated ``normal``
  (the initial value) or ``initial`` resetting
  it away, ``inherit`` and ``unset`` taking the
  container's override (the property inherits),
  and a block's own tag escaping the
  container's whole; an unquoted or empty tag,
  a tag over eight characters or with a space
  inside it, a quote, a backslash escape, or a
  non-ASCII character in it, more than one
  string, ``url()``, ``revert``, ``var()``,
  ``calc()``, a vendor-prefixed spelling, any
  other value, and an override on the page
  frame, an inline element, an image, a table,
  or a cell state nothing either and fetch
  nothing; the override only changes which
  glyphs the reader's font shows for that
  block — the words stay on the page and in
  search, and the reader's own controls outside
  the block are unaffected — and printing
  resets it to ``normal``.
  A stated ``font-kerning`` on a boxed block rides beside
  the language override: its canonical form — whether the
  font's own kerning pairs, the tighter fit of an ``AV``
  or a ``To``, shape the block's words, ``normal`` asking
  for them and ``none`` switching them off for a passage
  set letter by letter — read inline and from stylesheets
  under the same cascade, the one keyword lowercased
  however the book cased it, a container's kerning
  stamped on each block inside it with the nearest stated
  keyword winning whole, a stated ``auto`` (the initial
  value, the reader letting the font decide) or
  ``initial`` resetting it away, ``inherit`` and
  ``unset`` taking the container's kerning (the property
  inherits), and a block's own keyword escaping the
  container's whole; two keywords, a length, a quoted
  keyword, a backslash escape, ``url()``, ``revert``,
  ``var()``, ``calc()``, a vendor-prefixed spelling, any
  other value, and kerning on the page frame, an image, a
  table, or a cell stamp no block either and fetch
  nothing — a run inside the block still carries its own
  stated kerning, as runs always have; the kerning only
  changes how closely the reader's font fits that block's
  letters — the words stay on the page and in search, and
  the reader's own controls outside the block are
  unaffected — and printing resets it to ``auto``.
  A stated ``box-decoration-break`` on a boxed
  block rides beside the isolation: its canonical
  form — how a boxed note's border, padding,
  background, radius, and shadow behave where its
  box breaks across lines, columns, or pages,
  ``clone`` wrapping every fragment in the full
  decoration, as a callout split over two pages
  keeps its frame on both halves — read inline and
  from stylesheets under the same cascade, the one
  keyword lowercased however the book cased it, a
  container's break behaviour stamped on each block
  inside it with the nearest stated keyword winning
  whole, a stated ``slice`` (the initial value, the
  decoration cut at the break as if the box were
  whole) or ``initial``/``unset`` resetting it
  away, ``inherit`` taking the container's break
  behaviour, and a block's own keyword escaping the
  container's whole; ``auto`` and ``none`` (not
  values of this property), two keywords, a quoted
  keyword, a backslash escape, ``url()``,
  ``revert``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other value, and a
  break behaviour on the page frame, an inline
  element, an image, a table, or a cell stamp no
  block either and fetch nothing — the break
  behaviour rides at block level as the isolation
  does, so a ``clone`` stated for one highlighted
  phrase inside a paragraph does not ride; the
  keyword only shows where the block's decoration
  breaks, so a ``clone`` on a plain unboxed block
  changes nothing visible — the words stay on the
  page and in search, and the reader's own controls
  outside the block are unaffected — and printing
  resets it to ``slice``.
  A stated ``hyphenate-character`` on a text
  block rides beside the box decoration break:
  its canonical form — the mark shown where a
  word breaks across lines, a book in a
  language or house style that breaks with
  ``'—'``, ``'='``, or ``'·'`` instead of the
  usual hyphen — read inline and from
  stylesheets under the same cascade, a quoted
  string of one to three punctuation or symbol
  characters, a container's mark stamped on
  each block inside it with the nearest stated
  mark winning whole, a stated ``auto`` (the
  initial value, the mark left to the reader)
  or ``initial``/``unset`` resetting it away,
  ``inherit`` taking the container's mark, and
  a block's own mark escaping the container's
  whole; ``none`` and ``normal`` (not values
  of this property), an unquoted mark, a
  quoted word, a longer string, a backslash
  escape, ``url()``, ``revert``, ``var()``,
  ``calc()``, a vendor-prefixed spelling, any
  other value, and a mark on the page frame,
  an inline element, an image, a table, or a
  cell stamp no block either and fetch nothing
  — the mark rides at block level as the font
  kerning does, so a mark stated for one phrase
  inside a paragraph does not ride; the mark
  only shows where a word actually breaks —
  the words stay on the page and in search, and
  the reader's own controls outside the block
  are unaffected — and printing resets it to
  ``auto``.
  A stated ``initial-letter`` on a text
  block rides beside the hyphenation
  character: its canonical form — the
  drop cap a chapter opening sets, the
  first letter sized to span three lines
  and sunk two, ``initial-letter: 3 2``,
  or raised clear of the text beside
  it — read inline and from stylesheets
  under the same cascade, a plain
  decimal size above zero and at most
  ten, optionally followed by an
  integer sink of one to ten, a
  container's size stamped on each
  block inside it with the nearest
  stated size winning whole, a stated
  ``normal`` (the initial value, the
  first letter at the text's own size)
  or ``initial``/``unset`` resetting it
  away, ``inherit`` taking the
  container's size, and a block's own
  size escaping the container's whole;
  ``none`` and ``auto`` (not values of
  this property), a zero, negative, or
  over-ten size, a non-integer or
  out-of-range sink, a third value, a
  signed, exponent, or leading-dot
  spelling, a quoted value, a backslash
  escape, ``url()``, ``revert``,
  ``var()``, ``calc()``, a
  vendor-prefixed spelling, a
  ``::first-letter`` rule alone, any
  other value, and a size on the page
  frame, an inline element, an image, a
  table, or a cell stamp no block
  either and fetch nothing — the size
  rides at block level as the box
  decoration break does, so a size
  stated for one opening paragraph
  through a container sizes every block
  inside it; the size only ever sizes a
  first letter the book itself marks —
  no letter is invented, moved, or
  taken from the text, and where the
  browser does not support the
  property the block reads plain — the
  words stay on the page and in search,
  and the reader's own controls outside
  the block are unaffected — and
  printing resets it to ``normal``.
  A stated ``text-box-trim`` on a text
  block rides beside the initial
  letter: the one canonical keyword —
  the flush leading a heading or a
  caption is set with, the extra
  half-leading space above the first
  line and below the last trimmed
  away, ``text-box-trim: trim-both``,
  or at one end only,
  ``trim-start``/``trim-end`` — read
  inline and from stylesheets under
  the same cascade, a container's trim
  stamped on each block inside it with
  the nearest stated keyword winning
  whole, a stated ``none`` (the
  initial value, the line box keeping
  its full leading) or
  ``initial``/``unset`` resetting it
  away, ``inherit`` taking the
  container's trim, and a block's own
  trim escaping the container's whole;
  ``auto`` and ``normal`` (not values
  of this property), ``trim`` alone, a
  second keyword, a quoted value, a
  backslash escape, ``url()``,
  ``revert``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other
  value, and a trim on the page frame,
  an inline element, an image, a
  table, or a cell stamp no block
  either and fetch nothing — the trim
  rides at block level as the initial
  letter does, so a trim stated for one
  container trims every block inside
  it rather than only its first and
  last; the trim only ever takes
  leading space away — no word is
  moved, hidden, or taken from the
  text, and where the browser does not
  support the property the block reads
  with its full leading — the words
  stay on the page and in search, and
  the reader's own controls outside
  the block are unaffected — and
  printing resets it to ``none``.
  A stated ``text-box-edge`` on a text block
  rides beside the text box trim: the
  canonical form — the edge a trimmed heading
  or caption aligns to, the cap height above
  and the alphabetic baseline below, ``text-
  box-edge: cap alphabetic``, one keyword
  naming both edges or two naming the over
  edge then the under, two equal keywords
  riding as the one they name — read inline
  and from stylesheets under the same cascade,
  a container's edge stamped on each block
  inside it with the nearest stated edge
  winning whole, a stated ``auto`` (the
  initial value, the browser choosing the
  edge) or ``initial``/``unset`` resetting it
  away, ``inherit`` taking the container's
  edge, and a block's own edge escaping the
  container's whole; ``none`` and ``normal``
  (not values of this property), ``auto``
  beside a keyword, a third keyword, a quoted
  value, a backslash escape, ``url()``,
  ``revert``, ``var()``, ``calc()``, a vendor-
  prefixed spelling, any other value, and an edge on
  the page frame, an inline element, an image,
  a table, or a cell stamp no block either and
  fetch nothing — the edge rides at block
  level as the trim does, so an edge stated
  for one container edges every block inside
  it rather than only its first and last; the
  edge only ever chooses where a trim aligns —
  no word is moved, hidden, or taken from the
  text, and where the browser does not support
  the property (or no trim is stated) the
  block reads as before — the words stay on
  the page and in search, and the reader's own
  controls outside the block are unaffected —
  and printing resets it to ``auto``.
  The ``text-box`` shorthand naming the
  trim and the edges together
  (``text-box: trim-both cap alphabetic``)
  is read beside the longhands, inline and
  from stylesheets, expanded in declaration
  order with a longhand it omits reset to
  its initial value, so a later shorthand
  overrides an earlier longhand on both and
  a later longhand overrides the
  shorthand's beside it; two trim keywords,
  a third edge keyword, ``auto`` beside an
  edge keyword, or a global keyword beside
  another state nothing.
  A stated ``margin-trim`` on a text
  block rides beside the text box trim:
  the canonical combination — the trimmed
  child margins a boxed aside is set with,
  the first child's top margin and the
  last child's bottom margin trimmed where
  they meet the container's edges,
  ``margin-trim: block-start block-end``,
  or at the inline edges,
  ``inline-start``/``inline-end``, any
  combination of the four each at most
  once, single-spaced in block-start,
  block-end, inline-start, inline-end
  order however the book stated them —
  read inline and from stylesheets under
  the same cascade, a container's trim
  stamped on each block inside it with the
  nearest stated combination winning
  whole, a stated ``none`` (the initial
  value, child margins standing as stated)
  or ``initial``/``unset`` resetting it
  away, ``inherit`` taking the container's
  trim, and a block's own trim escaping
  the container's whole;
  ``auto``, ``normal``, and ``revert`` (not
  values of this property), a repeated
  token, ``none`` beside another token, a
  quoted value, a backslash escape,
  ``url()``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other
  value, and a trim on the page frame, an
  inline element, an image, a scene break,
  a table, or a cell stamp no block either
  and fetch nothing — the trim rides at
  block level as the text box trim does, so
  a trim stated for one container rides
  every block inside it rather than only
  its edge children; the trim only ever
  takes child margin space away at the
  container's edges — no word is moved,
  hidden, or taken from the text, and where
  the browser does not support the property
  the block reads with its margins standing
  — the words stay on the page and in
  search, and the reader's own controls
  outside the block are unaffected — and
  printing resets it to ``none``.
  A stated ``initial-letter-align`` on a text
  block rides beside the initial letter:
  the one canonical keyword — how the drop
  cap a chapter opening sets aligns against
  the text beside it, ``alphabetic`` on the
  alphabetic baseline, ``hanging`` on the
  hanging baseline, ``ideographic`` on the
  ideographic baseline,
  ``initial-letter-align: hanging`` beside
  the ``initial-letter`` size it aligns —
  read inline and from stylesheets under
  the same cascade, a container's alignment
  stamped on each block inside it with the
  nearest stated keyword winning
  whole, a stated ``auto`` (the initial
  value, the alignment chosen from the
  script of the letter itself)
  or ``initial``/``unset`` resetting it
  away, ``inherit`` taking the container's
  alignment, and a block's own alignment
  escaping the container's whole;
  ``normal``, ``none``, and ``revert`` (not
  values of this property), a second
  keyword, a quoted value, a backslash
  escape, ``url()``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other
  value, and an alignment on the page frame, an
  inline element, an image, a scene break,
  a table, or a cell stamp no block either
  and fetch nothing — the alignment rides at
  block level as the initial letter does, so
  an alignment stated for one container rides
  every block inside it, and an ``auto``
  reset meant to realign one block inside an
  aligned container does not ride; the
  alignment only ever aligns a first letter
  the book itself marks — no letter is
  invented, moved, or taken from the text,
  and where the browser does not support the
  property the block reads at the automatic
  alignment — the words stay on the page and in
  search, and the reader's own controls
  outside the block are unaffected — and
  printing resets it to ``auto``.
  A stated ``font-palette`` on a text block
  rides beside the margin trim: the one
  canonical keyword — which palette of a
  colour font a passage is drawn with,
  ``light`` or ``dark`` for the font's own
  light or dark palette, or a custom palette
  name the book states, ``font-palette:
  --my-palette`` — read inline and from
  stylesheets under the same cascade,
  reduced to the keyword lowercased however
  the book spelled it or the custom name as
  a bounded dashed identifier with its case
  preserved, the ``@font-palette-values``
  rules that would define a custom name not
  read, so the name rides as stated and the
  browser resolves it only if defined there,
  a container's palette stamped on each
  block inside it with the nearest stated
  palette winning whole, a stated ``normal``
  (the initial value, the font's own default
  palette) or ``initial``/``unset``
  resetting it, ``inherit`` taking the
  container's palette, and because the
  property inherits a stated reset switching
  off a container's palette for that block,
  and a block's own palette escaping the
  container's whole; ``none``, ``auto``, and
  ``revert`` (not values of this property),
  a second keyword or name, a global keyword
  beside another value, a quoted value, a
  backslash escape, ``url()``, ``var()``,
  ``calc()``, a vendor-prefixed spelling, an
  overlong or malformed dashed identifier,
  any other value, and a palette on the page
  frame, an inline element, an image, a
  scene break, a table, or a cell stamp no
  block either and fetch nothing — the
  palette rides at block level as the margin
  trim does, so a palette stated for one
  container rides every block inside it; the
  palette only ever chooses among the colour
  font's own palettes — no colour is
  invented and no word is moved, hidden, or
  taken from the text, and where the browser
  or the font does not support the property
  the block reads in the font's own palette
  — the words stay on the page and in
  search, and the reader's own controls
  outside the block are unaffected — and
  printing resets it to ``normal``.
  A stated ``overflow-anchor`` on a text
  block rides beside the margin trim: the
  one canonical keyword ``none`` — whether
  the browser may hold the scroll position
  against a chat-like or log-like passage
  when content above it changes size,
  ``overflow-anchor: none`` stilling that
  anchoring so the view must not jump — read
  inline and from stylesheets under the same
  cascade, reduced to the keyword lowercased
  however the book spelled it, a container's
  ``none`` stamped on each block inside it
  with the nearest stated ``none`` winning
  whole, a stated ``auto`` (the initial
  value, anchoring left to the browser) or
  ``initial``/``unset`` resetting it,
  ``inherit`` taking the container's
  ``none``, and because the property does
  not inherit a stated reset not undoing a
  stilled container's stamp, and a block's
  own ``none`` escaping the container's
  whole; ``normal`` and ``revert`` (not
  values of this property), a second
  keyword, a global keyword beside another
  value, a quoted value, a backslash escape,
  ``url()``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other value,
  and an anchoring on the page frame, an
  inline element, an image, a scene break, a
  table, or a cell stamp no block either and
  fetch nothing — the anchoring rides at
  block level as the margin trim does, so a
  ``none`` stated for one container stills
  every block inside it; the anchoring only
  ever tells the browser whether it may hold
  the scroll position against the block — no
  word is moved, hidden, or taken from the
  text, and where the browser does not
  support the property the block anchors as
  before — the words stay on the page and in
  search, and the reader's own controls
  outside the block are unaffected — and
  printing resets it to ``auto``.
  A stated ``hyphenate-limit-chars`` on a text
  block rides beside the hyphenate character: one
  to three space-separated integers, each from 1
  to 100 — how short a word may be and still break
  across lines, and how few characters may be left
  before and after the break,
  ``hyphenate-limit-chars: 6 3 2`` breaking no
  word under six characters and leaving at least
  three before the hyphen and two after it so a
  break never strands a syllable in a narrow
  column — read inline and from stylesheets under
  the same cascade, reduced to the canonical
  integers with leading zeros and a leading ``+``
  dropped, a container's limits stamped on each
  block inside it with the nearest stated limits
  winning whole, a stated ``auto`` (the initial
  value, the limits left to the reader and
  language) or ``initial``/``unset`` resetting
  them, ``inherit`` taking the container's limits,
  and a stated reset not undoing a limited
  container's stamp, and a block's own limits
  escaping the container's whole; ``none``,
  ``normal``, and ``revert`` (not values of this
  property), a fourth integer, a zero, negative,
  fractional, or over-100 value, a unit or
  percentage, a quoted value, a backslash escape,
  ``url()``, ``var()``, ``calc()``, a
  vendor-prefixed spelling, any other value, and
  limits on the page frame, an inline element, an
  image, a scene break, a table, or a cell stamp
  no block either and fetch nothing — the limits
  ride at block level as the hyphenate character
  does, so limits stated for one container govern
  every block inside it; the limits only govern
  where a word may break — no word is moved,
  hidden, or taken from the text, and where the
  browser does not support the property the block
  breaks by the browser's own limits — the words
  stay on the page and in search, and the reader's
  own controls outside the block are unaffected —
  and printing resets them to ``auto``.
  A stated ``hyphenate-limit-lines`` on a text
  block rides beside the hyphenation limits: one
  integer from 1 to 100 — how many lines in a row
  may end with a hyphen before the next line must
  break whole, ``hyphenate-limit-lines: 2``
  letting two lines in a row end hyphenated and
  no third so the hyphens never form a ladder
  down the margin of a narrow column — read
  inline and from stylesheets under the same
  cascade, reduced to the canonical integer with
  leading zeros and a leading ``+`` dropped, a
  container's cap stamped on each block inside
  it with the nearest stated cap winning whole,
  a stated ``no-limit`` (the initial value, no
  cap on consecutive hyphenated lines) or
  ``initial``/``unset`` resetting it, ``inherit``
  taking the container's cap, and a stated reset
  not undoing a limited container's stamp, and a
  block's own cap escaping the container's
  whole; ``none``, ``normal``, ``auto``, and
  ``revert`` (not values of this property), a
  second integer, a zero, negative, fractional,
  or over-100 value, a unit or percentage, a
  quoted value, a backslash escape, ``url()``,
  ``var()``, ``calc()``, a vendor-prefixed
  spelling, any other value, and a cap on the
  page frame, an inline element, an image, a
  scene break, a table, or a cell stamp no block
  either and fetch nothing — the cap rides at
  block level as the hyphenate character does,
  so a cap stated for one container governs
  every block inside it; the cap only governs
  how many lines in a row may end hyphenated —
  no word is moved, hidden, or taken from the
  text, and where the browser does not support
  the property the block breaks by the browser's
  own limit — the words stay on the page and in
  search, and the reader's own controls outside
  the block are unaffected — and printing resets
  it to ``no-limit``.
  A stated ``hyphenate-limit-zone`` on a text
  block rides beside the consecutive-line cap:
  one bounded length or percentage — the space
  at the end of a line within which hyphenation
  is avoided, ``hyphenate-limit-zone: 8%``
  keeping a word near the line's end whole
  unless breaking it would leave more than that
  much of the line empty, so a short last word
  is not split for a ragged edge — read inline
  and from stylesheets under the same cascade,
  reduced to the bounded canonical form, lengths
  converted approximately to em and clamped to
  0–10em and a percentage kept as a percentage
  of the line and clamped to 0–50%, at most two
  decimal places, a container's zone stamped on
  each block inside it with the nearest stated
  zone winning whole, a stated ``0`` (the
  initial value, no zone at all) or
  ``initial``/``unset`` resetting it, ``inherit``
  taking the container's zone, and a stated reset
  not undoing a zoned container's stamp, and a
  block's own zone escaping the container's
  whole; ``none``, ``normal``, ``auto``,
  ``no-limit``, and ``revert`` (not values of
  this property), a negative or unitless nonzero
  value, a second value, a viewport unit, a
  quoted value, a backslash escape, ``url()``,
  ``var()``, ``calc()``, a vendor-prefixed
  spelling, any other value, and a zone on the
  page frame, an inline element, an image, a
  scene break, a table, or a cell stamp no block
  either and fetch nothing — the zone rides at
  block level as the hyphenate character does,
  so a zone stated for one container governs
  every block inside it; the zone only governs
  whether a word near the line's end may break —
  no word is moved, hidden, or taken from the
  text, and where the browser does not support
  the property the block breaks by the browser's
  own zone — the words stay on the page and in
  search, and the reader's own controls outside
  the block are unaffected — and printing resets
  it to ``0``.
  Hidden content stays hidden
  (2026-12-13): a stated CSS ``display: none`` (inline or
  stylesheet class, same cascade) or the ``hidden`` attribute
  hides the element and its whole subtree — an answer key or
  duplicate navigation block the book withholds from the flow
  no longer shows in the reader or in full-text search; a
  hidden list item consumes no number, a hidden cell leaves
  the table grid, a hidden heading does not become the
  chapter title, and a stated display of any other read value
  shows the element again, overriding ``hidden`` as an
  author's stylesheet does in a browser. A stated CSS
  ``visibility: hidden`` (inline or stylesheet class, same
  cascade) likewise keeps its words and pictures out,
  inheriting until a descendant states ``visibility:
  visible`` again, while keeping its place — a hidden list
  item still consumes its number and a hidden cell stays in
  the grid empty; ``visibility: collapse`` removes a table
  row, row group, or cell from the grid and elsewhere reads
  as hidden. A stated CSS ``opacity`` of zero (inline or
  stylesheet class, same cascade) likewise keeps its words
  and pictures out while keeping its place, and nothing
  inside it shows again — opacity multiplies down the tree,
  so a descendant stating ``visibility: visible`` or its
  own ``opacity: 1`` stays out, as in a browser; a partial
  opacity shows at full strength (fading is not rendered)
  and the stated number is never kept. Multi-keyword
  display values are not read.
  A stated text direction (``dir="rtl"``/
  ``dir="ltr"`` or CSS ``direction: rtl``/``ltr``, inline or
  stylesheet class, same cascade with CSS beating the
  ``dir`` hint; inherited from the html/body or a container
  until a nested passage states the other direction) is kept
  as ``rtl``/``ltr`` on the block, the table cell, and the
  inline run, so a right-to-left chapter reads
  right-to-left — ``direction`` inherits with ``ltr``
  its initial value, so a stated ``initial`` states
  that ``ltr`` again, carried so a nested reset
  inside an ``rtl`` container keeps its own
  direction, a stated ``inherit``/``unset`` keeps
  the enclosing value over a ``dir`` hint beside
  it, and ``revert``, a keyword beside another or
  twice, quoted or functional values, and
  vendor-prefixed spellings state nothing; the
  value only governs the directionality of content
  the reader already renders, the bidirectional
  algorithm itself being the browser's;
  ``dir="auto"``/invalid values and
  ``<bdi>``/``<bdo>`` are not read. A stated
  CSS ``text-indent`` (the classic book paragraph's first-line
  indent by class, or a bibliography's negative hanging indent;
  inline or stylesheet class, same cascade; inherited from the
  html/body or a container, a stated zero switching it off; a
  unitless nonzero value and the ``hanging``/``each-line``
  keywords not read) is kept as ``indent``/``hanging`` on the
  block and shown at one fixed indent — the stated length
  itself is never kept. A stated CSS ``white-space`` (verse
  or code set by class, ``.verse { white-space: pre-wrap; }``;
  inline or stylesheet class, same cascade; inherited from
  the html/body or a container, a stated ``normal``/``nowrap``
  switching it off) is kept as one allowlisted word on the
  block: ``pre``/``pre-wrap``/``break-spaces`` preserve the
  author's line breaks and runs of spaces in the extracted
  text and its segments, ``pre-line`` preserves the breaks
  while space runs collapse, and the reader shows every
  preserved block at one fixed ``white-space:pre-wrap`` (a
  stated ``pre`` wraps long lines instead of overflowing the
  column; ``nowrap``'s no-wrap showing is not rendered). A
  ``<pre>`` block preserves its breaks unstated the same way,
  a stated ``normal``/``nowrap`` flattening it again; blank
  lines at a preserved block's edges are dropped and at most
  one empty line stands in a row inside it. A ``white-space``
  on an inline element or a table cell and the
  ``white-space-collapse`` longhand are not read. A line break stated with ``<br>`` (verse, addresses,
  and signatures marked with ``<br/>`` and no CSS) is the
  author's own break inside the block: each line cleaned as
  flowing prose while a source-formatting newline still
  collapses to a space, the lines joining with a break in
  the extracted text and its segments, shown at one fixed
  ``white-space:pre-line`` — in links, emphasis, list items,
  and table cells, XHTML and HTML-fallback alike, a stray
  ``</br>`` included as a browser reads it; breaks at a
  block's edges are dropped and a run of breaks inside it is
  at most one empty line, and no attribute of the element is
  read. A scene break stated with ``<hr>`` stands as its own
  block between the scenes it separates — in containers and
  inside paragraphs and list items, XHTML and HTML-fallback
  alike — with ``* * *`` as its plain text so search agrees,
  shown in the reader as a bare rule with no attribute or
  style from the book read; consecutive breaks collapse to
  one and a break at a chapter's edge is dropped, a hidden
  break stays hidden, and one inside a table cell is only a
  separator between its words. Ruby annotations
  (``<ruby>``/``<rt>`` — furigana, pinyin, a gloss over a
  word) keep base and annotation apart instead of running
  together on the line: ``<rb>`` is base, ``<rtc>`` groups
  annotations, the ``<rp>`` fallback parentheses are never
  read, and the reader rebuilds a bare ``<ruby>``/``<rt>``
  around the escaped parts with no attribute or style from
  the book read, the browser setting the annotation over
  the base at its own default position and size, while the
  extracted plain text reads ``base(annotation)`` so search
  agrees. Emphasis and vetted internal links inside or
  around the base or the annotation survive, in table
  cells, XHTML and HTML-fallback alike (sloppy HTML closing
  a base/annotation by implication, an unclosed ruby ending
  with its block); a hidden ruby or annotation stays
  hidden, and a stray ``<rt>`` reads as an annotation with
  no base. Complex double-sided ``<rtc>`` grouping and
  nested ruby are flattened to annotations in order.
  Collapsible sections (``<details>``/``<summary>`` — a
  spoiler, an answer key, an aside) keep the label apart
  from the folded content instead of flattening both into
  prose: the first ``<summary>`` child is the
  always-visible label wherever it sits, a second summary
  is ordinary content, content stated before the summary
  is still content shown after the label, and a section
  with no summary is rebuilt without one so the browser
  supplies its own default label. The reader rebuilds a
  bare ``<details>``/``<summary>`` carrying only the book's
  stated ``open``, no other attribute or style from the
  book read, the browser's own disclosure folding the
  content with no script at the reader's own styling,
  while the extracted plain text reads summary then
  content so search agrees. Emphasis, vetted internal
  links, and images inside the summary or the content
  survive, nested sections and sections in containers and
  list items included, XHTML and HTML-fallback alike
  (sloppy HTML closing a section with its item, an
  unclosed section ending with its chapter); a hidden
  section, label, or content stays hidden, empty sections
  are dropped and nesting past eight levels flattens so a
  hostile chapter cannot flood the page with widgets, and
  a section inside a table cell or caption flattens into
  it, summary then content separated by spaces.
  Captioned figures (``<figure>``/``<figcaption>`` — a picture,
  a code listing, a table with its caption) keep the caption
  attached to what it captions instead of flattening it into a
  loose paragraph beside an invented caption from the image's
  alternative text: the first ``<figcaption>`` child is the
  caption, kept where the book places it — before the content,
  after it, or between blocks — a second figcaption is ordinary
  content, a figcaption nested in a container is not the
  caption, and a figure stating no caption is not grouped at
  all. The reader rebuilds a bare ``<figure>``/``<figcaption>``
  with no attribute or style from the book read, at the reader's
  own styling, an image inside showing its alternative text only
  as alternative text, while the extracted plain text reads
  content and caption in the book's order so search agrees.
  Emphasis, vetted internal links, and images in the caption or
  the content survive, nested figures and figures in containers,
  list items, and sections included, XHTML and HTML-fallback
  alike (sloppy HTML closing a figure with its item, an unclosed
  figure ending with its chapter); a hidden figure, caption, or
  content stays hidden — a stated but hidden or empty caption
  still groups the figure, so no caption is invented in its
  place — empty figures are dropped and nesting past eight
  levels flattens so a hostile chapter cannot flood the page
  with figure boxes, and a figure inside a table cell or caption
  flattens into it, content and caption separated by spaces. The
  figure's own layout and styling are not read. Font
  families and sizes from the book are still not
  read; a stated text colour is read only in the
  bounded canonical subset above.
  Still
  missing: EPUB/PDF layout (CSS layout/positioning, visual
  positioning), PDF JPEG 2000 images and JBIG2 beyond generic and arithmetic symbol/text regions
  (not listed rather than shown broken; JBIG2 immediate generic
  regions, MMR or arithmetic-coded (MQ, templates 0-3),
  decode since 2026-12-16
  (`cypherlibrary/jbig2.py`, `tests/test_pdf_jbig2.py`): the
  embedded segment stream is parsed and validated, regions are
  combined over the page default pixel with the five operators,
  T.88 polarity is turned round into PDF samples, and
  `/JBIG2Globals` symbol dictionaries are decoded; typical
  prediction (repeated rows), the extended template (twelve
  adaptive pixels, T.88 amendment 2) and arithmetic-coded
  symbol dictionaries/text regions (every reference
  corner, strip heights 1/2/4/8, transposed or not) and
  pattern dictionaries/halftone regions (MMR or arithmetic
  collective patterns, Gray-coded gray-scale bitplanes on a
  grid at any offset or angle, skip mask included) and generic
  refinement regions (templates 0 and 1 against an intermediate
  region's bitmap) and refinement/aggregate dictionary symbols
  (a new symbol re-coded against an earlier one, or stamped
  together from several, refined instances included) decode
  too, generic refinement typical prediction included, and
  Huffman-coded symbol dictionaries/text regions decode too
  (standard tables B.1 to B.15, custom tables segments,
  collective bitmaps MMR-coded or uncompressed, the run-coded
  symbol ID table, refined instances included -- the
  refinement bitmap arithmetic-coded in its own stated-size
  block), and Huffman refinement/aggregate dictionary symbols
  decode too (instance counts from the selected or a custom
  table, fixed-length symbol IDs, aggregates stamped under
  the standard tables, a single symbol re-coded against an
  earlier one in its stated-size block). CCITT fax
  scanned pages decode since 2026-12-13 — Group 3 1D/2D and
  Group 4 to PNG under the same caps, DecodeParms honoured,
  hostile runs bounded by the stated columns; LZW content
  streams and images decode since 2026-12-13, EarlyChange 0 and 1,
  predictors undone, output capped like Flate; inline images
  `BI`/`ID`/`EI` read since 2026-12-13 under the same caps, their
  undeclared-length data end accepted only where the bytes decode
  as claimed; painted one-bit image-mask stencils decode
  since 2026-12-13 — black where the stencil paints,
  transparent where it does not, `/Decode` honoured, fill
  colour not recovered, an explicit `/Mask` stencil kept as
  the picture's alpha; colour-key `/Mask` arrays decode since 2026-12-13 — a pixel inside every stated per-component range becomes transparent, ranged over raw sample values (indexed keys range over the palette index, inline images included), a malformed array ignored like a broken stencil, JPEG/CCITT pictures staying opaque), and a
  signed installer / package-index release a non-technical person
  uses without Python. Reproducible release archive done
  (2026-12-12): `scripts/build_release.py` builds a byte-identical
  source archive from an allowlist (shelf data, keys, and caches
  cannot enter it; symlinks refuse the build) with a `SHA256SUMS`
  manifest inside and a checksum file beside it, and verifies a
  downloaded archive as hostile input (caps, regular files under one
  prefix, every file listed and matching — extras fail; hardened
  2026-12-13 so the caps bind verify's own work — refused members
  count, decompression is budgeted, the problem list is capped, and
  non-regular archive/checksum files are refused unread — and the
  build refuses anything verify would reject). Signing the
  checksum is a documented operator step with a key kept outside the
  tree (docs/RELEASE.md); an unsigned checksum proves integrity
  against the manifest, not who built it. Reader display settings
  done (2026-12-14): a `/display` page sets text size
  (small/default/large/extra-large, large printing 13pt and
  extra-large 15pt), a serif or sans-serif typeface, line
  spacing (compact/default/relaxed, applying when printing too),
  theme (system/light/dark — light paper on a dark system or
  a dark page on a light one, printing always black on white),
  reading width (narrow/default/wide column on a wide screen,
  the screen itself on a phone, the paper's own width in print),
  text alignment (left, the usual ragged right, or justified
  like a printed book — reading text only, printing too,
  plain-text works staying left), and paragraph spacing
  (compact/default/relaxed gap between reading paragraphs —
  three fixed steps, the default the gap the reader always had,
  reading text only, printing too, plain-text works keeping
  their own spacing),
  persisted locally in `display.json` — personal, owner-only,
  never synced or bundled, loaded as hostile input (exactly the
  written fields holding allowlisted words or defaults whole —
  a file from before line spacing, holding exactly the two older
  fields, from before the theme, holding exactly three, from
  before the reading width, holding exactly four, from before
  text alignment, holding exactly five, or from before paragraph
  spacing, holding exactly six, loads
  with the defaults it predates — so no file value can reach the
  stylesheet), saving guarded by the same per-process form token
  as progress. Reset to defaults done (2026-12-14): one button
  on the display page puts all seven choices back through the
  same token-guarded, atomic owner-only save — idempotent at the
  defaults, books and reading progress untouched — so a reader
  cannot trap themselves in a combination they cannot read. It
  styles the reader and the text extracted from
  books; a book's own stated sizes, colors, line spacing,
  alignment, and paragraph margins remain the book's where stated
  on the block itself, the setting is per shelf rather than per
  person (no accounts), and browser zoom still works.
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
  Parallel chunk requests done (2026-12-13): up to eight chunk
  requests per work in flight at once, windowed so a huge manifest
  never queues unbounded work or unverified bytes ahead of itself,
  sources still tried in reputation order per chunk (corrupt offers
  counted and routed around, a repeated chunk ID fetched once,
  reputation outcomes recorded under a lock from the fetch
  workers; a peer answering 429 switches to serialized chunk
  requests for the rest of the sync, with 429 retries bounded by
  cumulative wait so workers cannot contend with each other past a
  tight chunk budget). Rarest-first scheduling across works done
  (2026-12-13): a sync fetches pledged works first, then works by
  fewest sources this shelf has itself seen serving verified chunks
  (unknown counts as one claimed copy, verified-rare before unknown,
  a pending partial before a fresh start, work ID breaks ties), so
  catalog order — the offering peer's choice — cannot fill the disk
  budget with common works before the rare one is safe.
  Load-spreading done (2026-12-13): chunk first choice
  rotates across sources by rank weight (best-known shelf asked
  most, never exclusively; fallbacks in reputation order), so
  parallelism balances load between shelves instead of hammering
  the best-known one. Chunk-level rarest-first done (2026-12-13):
  `/catalog` states per-chunk availability as a bitmap per
  manifest (total capped; omitted past the cap means unknown,
  never absence), chunks are asked fewest-claimed-holders first,
  claiming shelves before unknown-status shelves before shelves
  stating they lack the chunk, first choice spreading among the
  claimants. A lying statement changes only the order — every
  source stays a fallback and every byte is hash-verified;
  malformed bitmaps are ignored entry by entry. Speed-aware
  first choice done (2026-12-13): stride scheduling by rank
  weight scaled by each source's measured time to serve verified
  chunks in this sync (EWMA seconds per byte, sub-5ms floored as
  noise, at most a fourfold cut so a slow shelf keeps being
  probed, unmeasured sources explored at full weight, in-flight
  requests counting against the effective pass, solo choices
  advancing no pass); measurements are per-sync only, never
  persisted or gossiped.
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
  OPERATOR.md); nothing built-in manages that forwarding.
  Encrypted peer links done (2026-12-12): `serve --tls-cert
  cert.pem --tls-key key.pem` serves the shelf over HTTPS
  (TLS 1.2+), so catalog and chunks are not readable on the path;
  peers sync to the `https://` address verified against the system
  trust store, or pin a home shelf's self-signed certificate with
  `sync --tls-ca cert.pem` / `sync-known --tls-ca ...` (only that
  anchor is trusted, also inside the SOCKS5 tunnel; verification is
  never skipped and there is no unverified mode). Unusable
  certificate material fails closed instead of serving plain HTTP,
  and serving plain HTTP beyond loopback warns. Proxy in the
  other dialing commands done (2026-12-12): `fetch-list --proxy
  ...` routes every download and redirect through the same SOCKS5
  proxy under the same checked-redirect and private-address rules
  (the proxy is not a LAN-probe bypass), and `check-address
  --proxy ...` probes through it — the only way to check a
  `.onion` shelf, which `check-address`/`announce` now classify
  as `onion` with a proxy-only warning; both fail closed on a
  dead proxy, and environment proxy variables cannot reroute even
  the direct forms of these commands. Handshake/address
  hardening done (2026-12-13): one deadline bounds dialing the
  proxy and the whole greeting/reply (a dripping proxy held a
  sync 4.4s against a 0.6s timeout, reproduced), scoped IPv6
  destinations are refused instead of packed zone-less,
  alternate IPv4 spellings travel as the address they name, and
  the proxy host is validated however the config was built.
  Self-signed serving without
  hand-minting done (2026-12-12): `serve --tls-auto
  [--tls-name <name-or-ip>]` generates a self-signed certificate
  once (via the `openssl` command; missing openssl fails closed),
  keeps the key owner-only under the data directory, reuses the
  pair on later serves so peers pin one stable file, covers
  localhost/loopback plus the names peers will dial (hostile or
  wildcard names refused), and prints the SHA-256 fingerprint for
  checking over a trusted channel. Half a pair, an expired
  certificate, a symlinked tls folder, or a requested name the
  existing certificate does not cover all refuse to serve with the
  remedy named, and the plain-HTTP warning now points at
  `--tls-auto`. Reuse hardening done (2026-12-13): coverage is
  judged by exact SAN entry, not substring (`example.com.evil.org`
  no longer passes as covering `example.com`, nor `192.0.2.40` as
  `192.0.2.4`; equivalent IPv6 spellings are the same entry),
  reuse re-tightens a loosened key/folder to owner-only, a
  non-regular file at either path is named instead of reported as
  half a pair, the fingerprint reads only a bounded regular file,
  and openssl timeouts fail closed by name. Still missing: encryption
  by default for every shelf (plain HTTP remains an explicit
  operator choice — it is not silently switched, because peers
  must dial `https://` and hold the pin), and any anonymity
  guarantee beyond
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
  no text to find. Scan hardening (2026-12-13): the character
  budget now binds inside one oversized work (a 32 MiB TXT of small
  repeated words previously cost ~23s on every search, past the
  budget and never cached), and matching counts distinct words per
  bounded chunk instead of folding every word in Python. Faceted
  catalog search done (2026-12-12):
  `search --language/--format/--tag/--author/--year-from/--year-to/
  --curator/--held-only` and the reader's filter fields narrow the
  ranked results (any value within a facet, every facet across;
  tag/author accent-insensitive, curator by full key or 8+ hex
  prefix, held-only answered by the node from its own chunks);
  filters alone browse that slice, a work with no stated year
  matches no year range, and malformed filters are reported as
  errors instead of looking like an empty library. Honest limit:
  facet fields are curator-asserted claims — only the curator key
  is proven by the signature. Catalog-search hardening
  (2026-12-13): prepared records are cached in memory (bounded by
  entries and characters, keyed by exact field values) and filters
  fold their own values once, instead of every search re-folding
  and re-tokenizing the whole catalog — a few hundred
  near-maximum accented records, or an ordinary 20,000-record
  catalog, previously cost most of a second per query, paid again
  identically on every repeat. Persistent full-text index done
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
  revocation still apply. Holder statements done (2026-12-12):
  `holders publish` signs the works a shelf holds complete under
  its node key (valid 7 days, explicit opt-in only — the statement
  reveals what the shelf holds to everyone gossip reaches), and
  statements relay on sync (`GET /holders`) and in catalog
  bundles, so `health` shows claimed holders from shelves never
  met. A claim is never counted as a copy — the signature proves
  who claimed, fresh keys are free — forged/expired/future-dated
  statements and replay of an older statement are refused, and
  storage is capped (256 statements, 1,000 works each). Honest
  limit: a claim is a lead to sync from, not evidence a copy
  survives; a shelf that never publishes stays invisible beyond
  its sync partners.
- [x] Spam resistance: local curator trust lists, record filtering,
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
  table, and a cap of 32 simultaneous connections taken before a
  handler thread exists (hardened 2026-12-13: partial requests and
  TLS handshakes count against the cap, the handshake runs in the
  handler thread under a 60-second socket-inactivity bound shared
  by shelf/reader/relay instead of stalling the accept loop, and
  non-GET shelf methods answer `405` inside the limit); excess
  gets `429` (or `503` when full over plain HTTP, closed over
  HTTPS) with `Retry-After`, and this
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
  total. Fresh-key sync budget done (2026-12-14): per sync, at
  most 256 never-seen curator keys and 10,000 newly accepted
  records/collections from them (CLI
  `--max-new-curators-per-sync` /
  `--max-new-curator-items-per-sync`, 0 = known curators only,
  -1 = no limit); known curators (held material, pinning policy,
  follow/pledge, named successor) are exempt from that budget,
  duplicates and forgeries consume nothing, and excess is
  deferred — counted in the sync report, not stored, never
  fetched — so a starter commons still bootstraps in one round
  and a larger catalog over the next syncs. Per-curator item
  budget done (2026-12-14): every curator key, known or not, may
  add at most 10,000 newly accepted records/collections combined
  per sync (CLI `--max-items-per-curator-per-sync`, 0 = no new
  items from any curator, -1 = no limit), closing the hole where
  one known or once-admitted key could add up to the
  100,000-record per-sync cap in a single round; excess defers
  the same way, counted once across both budgets
  (`deferred_curator_items` / `deferred_curators`). Honest limit:
  per-sync rate limits, not cumulative caps or bans; re-syncing
  blindly admits the flood in slices. Bundle-import intake
  budget done (2026-12-14): the same two budgets bind each
  catalog-bundle import (CLI `import-catalog --max-new-curators`
  / `--max-new-curator-items` / `--max-items-per-curator`, same
  defaults and 0/-1 semantics), so one file handed over by
  anyone cannot store up to the 100,000-record section cap in a
  single explicit import; only newly accepted items count,
  excess is deferred and counted in the import report, a
  deferred record's manifest is not kept, and importing the
  same file again admits the next slice. Honest limit: a
  per-import rate limit, not a cumulative cap or a ban.
  Intake verify-budget hardening done (2026-12-15,
  `tests/test_intake_verify_budget.py`): cheap refusals now
  precede signature verification on the remaining signed-object
  intake paths — directory import/`entries()` (expired,
  older-than-winner, not-newer-than-held, and over-cap entries
  counted without verifying; a 601-entry padded directory went
  from 603 verifications to 2, re-import to 1), bundle
  peer/holder sections (not-newer-than-held refused unverified),
  announcement/holder/key-statement intake at their storage
  caps (a revocation about a known curator is never capped),
  and sync ingest of material signed with a revoked key.
  Anything still acceptable verifies exactly as before; forged
  entries in cheap-refusal positions count under that reason,
  not as rejected. Save-skip hardening done (2026-12-15,
  `tests/test_save_skip_hardening.py`): a save no longer
  re-serializes and rewrites every state file and lstats every
  chunk when nothing changed -- an unchanged save on a
  20,000-record / 20,000-chunk shelf went from ~1.2 s rewriting
  all eight state files to ~0.02 s rewriting none, skipping a
  file only while its on-disk stamp is exactly the one the
  last write left, so anything deleted, edited, or swapped for
  a symlink since is still repaired. First-save skip done
  (2026-12-15, `tests/test_first_save_skip.py`): loading now
  seeds that memory for files it read cleanly and completely
  -- the versioned catalog/collections/manifest dicts only
  when every entry was kept exactly once and round-trips
  exactly, the smaller sections by the digest of the bytes
  read, which their serialization must hash to -- so the
  first save after loading an unchanged 5,000-record shelf
  went from ~1.1 s rewriting all eight state files to
  ~0.01 s rewriting none, while a section loading cleaned
  (dropped, pruned, or repaired entries) is still written by
  that save, and only that section. Curator-collections
  hardening done (2026-12-15,
  `tests/test_curator_collections_hardening.py`): the reader
  curator page and a series history answer from the collections
  curator index instead of deriving every fork/current version
  on the shelf (50 pages over 50,000 collections with one match
  went from ~22.3 s to ~0.001 s), and the curator collections,
  forked-series/leaders, and history-link listings cap at 100
  with an honest shown-of-total count where they previously
  rendered megabytes. Work-page hardening done (2026-12-15,
  `tests/test_work_page_hardening.py`): the work page's record
  blocks and other-editions listing cap at 100 with the same
  honest count (5,000 records + 5,000 editions previously made
  a 5.9 MB page). Reader truncation notes done (2026-12-15,
  `tests/test_reader_truncation_notes.py`): the remaining reader
  listings that capped at 100 silently -- home catalog, a
  collection's works, a curator's catalogued works, the
  collections list, "Continue reading", and both search
  headers (the catalog search claimed "100 work(s) match" when
  125 did) -- now carry the same shown-of-total note, counted
  in distinct works where records dedupe and in resolvable
  entries where reading entries without a record are skipped;
  ordering, caps, and what is shown unchanged. CLI search
  truncation notes done (2026-12-15,
  `tests/test_cli_search_truncation.py`): `search --limit` and
  `search --full-text --limit` likewise state shown-of-total
  when more matched than the limit shows (records for the
  catalog listing, which lists one block per record; matches
  found for full-text, so the count stays honest when the scan
  itself hit its cap), and stay quiet at or above the total.
  Reader home catalog paging done (2026-12-15,
  `tests/test_reader_catalog_paging.py`): the home catalog pages
  past its 100-work cap (`/?page=N`, same title order in
  consecutive slices, each page stating which works it shows of
  the distinct-work total, Previous/Next only where such a page
  exists; a malformed page number is reported like a malformed
  search filter and a number past the end clamps to the last
  page). Reader collections paging done (2026-12-15,
  `tests/test_reader_collections_paging.py`): the collections
  list pages the same way (`/collections?page=N`, same name
  order, current-collection total; forked series stay on the
  first page and later pages say where they are). Reader
  collection-works paging done (2026-12-15,
  `tests/test_reader_collection_works_paging.py`): a
  collection's works page the same way
  (`/collection/<id>?page=N`, same curator order, total
  counting works with no local catalog record, which are listed
  too; header, history, and fork notes stay on every page).
  Reader search paging done (2026-12-15,
  `tests/test_reader_search_paging.py`): catalog search results
  page the same way (`/search?q=...&page=N`, ranked order,
  distinct works deduplicated before slicing so a work
  catalogued twice never eats two slots, Previous/Next
  preserving the query and facet filters; full-text search
  then still showed its first page only, and has since paged
  too, below). Reader curator-works paging done
  (2026-12-15, `tests/test_reader_curator_works_paging.py`): a
  curator's catalogued works page the same way
  (`/curator/<key>?page=N`, same title order, distinct works
  deduplicated before slicing so the total counts works, not
  records; header, key statement, and the collections section
  stay on every page, the collections section itself then
  still capped at its first 100 with its total; it has since
  paged too, below). Reader
  continue-reading paging done (2026-12-15,
  `tests/test_reader_continue_reading_paging.py`): the home
  "Continue reading" section pages the same way
  (`/?reading_page=N` -- a separate parameter, since the home
  catalog already pages as `page`; the two page independently
  and each pager carries the other's page, same
  most-recent-first order, entries with no catalog record here
  skipped before slicing so they never eat a slot and the
  total counts resolvable works only; a malformed
  `reading_page` is reported in the section with the catalog
  still listed). Reader curator-collections paging done
  (2026-12-15,
  `tests/test_reader_curator_collections_paging.py`): a curator
  page's collections section pages the same way
  (`/curator/<key>?collections_page=N` -- a separate parameter,
  since the curator's works below already page as `page`; the
  two page independently and each pager carries the other's
  clamped page, same name order; a malformed
  `collections_page` is reported in the section with the
  header, key statement, and works still listed, a malformed
  works `page` leaves the collections listing paged, and both
  malformed report both errors). Reader work-page paging done
  (2026-12-15, `tests/test_reader_work_page_paging.py`): a
  work page's catalog records and other editions page the
  same way (`/work/<id>?page=N` in catalog order and
  `?editions_page=N` -- a separate parameter, since the
  records above already page as `page`; the two page
  independently and each pager carries the other's clamped
  page, editions deduplicated by work before slicing so the
  total counts distinct edition works; a malformed `page` is
  reported in the records section with the header,
  held/catalog-only state, progress form, and editions still
  listed, a malformed `editions_page` likewise under "Other
  editions", and both malformed report both errors; the
  title and readable-format decision still consider every
  record). Reader full-text search paging done (2026-12-15,
  `tests/test_reader_fulltext_paging.py`): the last unpaged
  capped listing pages the same way
  (`/search?q=...&full=1&page=N`, ranked order in consecutive
  slices, each page stating which hits it shows of the total,
  Previous/Next preserving the query and the full-text flag;
  the bounded scan already collects and ranks every hit
  before its limit cuts the list, so asking for all of them
  costs no extra scan; the scanned/skipped/truncated and
  catalog-only notes stay on every page, a malformed page
  number is reported, and a number past the end clamps to the
  last page). CLI list paging done (2026-12-15,
  `tests/test_cli_list_paging.py`): `list` printed every catalog
  record unbounded — up to the 100k-record cap, with no total
  and no way to walk the catalog in slices; it now shows one
  page in the same title order (deterministic author/work/
  curator/record tie-breaks, so tied titles never overlap or
  skip across pages), 100 by default like the reader listings,
  `--limit`/`--offset` to walk it, `--limit 0` for all
  remaining records, each partial page stating which records
  it shows of the total and the next offset, an offset past
  the end saying so with the total, and negative values
  refused like search's. CLI listing paging done (2026-12-15,
  `tests/test_cli_listing_paging.py`): the remaining unbounded
  CLI listings — `collection list`, `key list`, `peers` — page
  the same way (100 by default, `--limit`/`--offset`,
  `--limit 0` for all remaining, shown-of-total note with the
  next offset, offset past the end and negatives handled as
  `list` handles them) in their existing orders with
  deterministic tie-breaks (collection name then curator/
  series/version, curator key, peer announcement time then
  node key); a collection entry — current or forked series —
  and a key statement's successor/reason lines are never split
  across pages. CLI listing paging, the rest, done (2026-12-15,
  `tests/test_cli_listing_paging_rest.py`): correcting the claim
  above that no CLI listing remained unbounded -- `trust list`
  (up to 10,000 blocked keys), `pledge list`, `holders list`,
  `reputation` / `reputation list`, and the shown rows of
  `health` (catalog-sized) still printed everything; all five
  now page through the same shared helpers (100 by default,
  `--limit` / `--offset`, `--limit 0` for all remaining,
  shown-of-total note, offset past the end and negatives handled
  as `list` handles them) in their existing orders with
  deterministic tie-breaks, multi-line entries never split.
  Health pages its shown rows only: summary counts, pledge
  warnings, and the closing explanation still cover every row
  and print on every page. Per-sync fetch-byte
  budget done (2026-12-14): item budgets bounded catalog growth
  but not download size, so newly fetched verified chunk bytes
  are capped per sync too (default 2 GiB, CLI
  `--max-fetch-mb-per-sync`, 0 = catalog only, -1 = no limit); a
  work whose missing chunks would exceed the remaining budget is
  deferred whole and counted (`deferred_fetch_works` /
  `deferred_fetch_bytes`, `fetched_bytes` in the report), smaller
  works proceed, a pending partial pays only for missing chunks,
  and successive syncs fetch the next slice. Honest limit:
  per-sync rate limit, not a cumulative cap; a work larger than
  the budget needs it raised, and `--max-storage-mb` remains the
  cumulative disk bound. Local peer reputation done (2026-12-12): per-address
  catalog/chunk outcomes this shelf itself observed
  (`reputation.json`, derived state) order `sync-known` (better
  peers first, each at its best-known address) and chunk
  fetching, and an address failing three or more times in a row
  is skipped for a bounded backoff (a minute doubling to at most
  an hour; `--force` dials anyway, an explicit `sync <url>` is
  never skipped). `reputation list`/`reset` inspect and forget
  it. Deliberately never gossiped, bundled, or exported — a
  shared score would be a Sybil and defamation machine — and a
  good score buys only being asked first, never weaker
  verification. A missing chunk counts for nothing and a catalog
  failure through a proxy is not blamed on the peer.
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
- [x] Documented, tested behaviour for the bad days: hostile peers,
  poisoned catalogs, mass node loss, key compromise. First slice
  done: `doctor`, a read-only integrity audit of a volunteer's
  shelf — every held work reassembled and hash-verified (missing /
  corrupt / wrong-size chunks and non-assembling manifests
  distinguished), catalog signatures checked, pending partials and
  orphan chunks counted, unreadable state files (including the
  fail-closed ones) reported by name with a suggested next step,
  exit code 1 on problems and 0 when healthy (warnings alone exit
  0), `--json` for scheduled checks. It audits the directory
  directly, never loading a node, so it changes nothing and cannot
  silently drop the corruption it is looking for. Second slice
  done: full shelf backup/restore — `backup <file>` writes the
  state files and chunks into one archive with a size/SHA-256
  manifest (read-only on the shelf, never overwrites, unknown
  files and symlinks skipped and reported, derived index left
  out, keys only with `--include-keys`), and `restore <file>`
  treats the archive as hostile (caps before extraction, path
  allowlist, traversal/symlink/encrypted entries refused, every
  file verified in staging before anything moves into a fresh or
  empty target, restored keys owner-only, `doctor` audits the
  result). Honest limits: the archive is not
  encrypted (with keys inside it is as sensitive as the keys), and
  the manifest is unsigned, so rewriting file and manifest
  together is not detected. Third slice done: safe shelf repair
  — `repair` is the narrow fix after `doctor`, directly on the
  data directory and never loading a node, dry run by default
  (reports exactly what would change, changes nothing; only
  `--apply` mutates, state files by write-then-replace). It
  deletes only provably unusable data: orphan chunks no held or
  pending manifest references, and referenced chunks whose bytes
  no longer hash to their name (manifest, pin, and catalog record
  stay, so a later sync re-fetches the missing chunks). It
  rewrites `records.json` / `collections.json` / `peers.json` /
  `holder_statements.json` dropping only entries that fail
  structural parsing or signature verification, plus expired
  announcements/statements, keeping every valid entry as parsed,
  and drops malformed `pinned.json` entries while keeping valid
  pins even when their manifest is missing (never silently
  unpinning). Key files, the fail-closed operator-choice files,
  manifests, unknown files, and symlinks are reported, never
  touched or followed; an unparseable state file is left exactly
  as it is with the remedy named, and orphan cleanup is refused
  while any manifest is unreadable, because then "referenced by
  nothing" cannot be proven. Exit code 1 when unrepairable
  problems remain (missing chunks, unreadable files), 0 when
  there is nothing to repair or the repairs applied cleanly;
  `--json` for scripts. It suggests `backup` first and `doctor`
  after and creates no backup itself. Honest limit: repair
  cannot recover lost bytes — a work whose corrupt chunk was
  deleted stays incomplete until a sync from a peer that holds
  it, or a backup restore, and if no peer holds it that copy is
  lost. Fourth slice done: bad-days drills — `drill [--json]
  [mass-node-loss|key-compromise]` rehearses both network-shaped
  bad days end to end in temporary directories with synthetic
  works and in-process sync only (nothing dials the network, the
  operator's `--data` shelf is never opened, read, or created;
  dispatched before Node construction like `doctor`). Mass node
  loss: an origin publishes works and a collection, four shelves
  replicate, the origin and three shelves are deleted, and a fresh
  reader syncing only from the survivor must retrieve
  byte-identical verified works while replication health flags
  them at-risk on survivor and reader; a total-loss sub-case (a
  work only the origin held, its record reaching a witness by
  bundle) asserts the bytes stay honestly unavailable — `get`
  fails, health says orphan, syncing from shelves that lack it
  conjures nothing. Key compromise: junk signed with a leaked
  curator key reaches and pins on a shelf, the owner's signed
  revocation naming a successor propagates by sync and by catalog
  bundle, purges the junk (and everything else that key signed,
  as documented), is refused thereafter, leaves other curators'
  records and already-pinned bytes exactly as documented, lets
  the successor publish material that syncs, refuses signing with
  the dead key, and cannot be rotated back to life. Structured
  step results, temporary shelves cleaned up even on failure,
  exit code 0 only when every step passes. Honest limit: an
  in-process rehearsal on one machine — it proves the mechanisms
  compose, not that a living network of independent shelves
  exists; health counts sources seen serving, so a lost shelf
  keeps counting until its sighting expires. Shelf-state hardening
  (2026-12-13): the node's own state files and chunk files are
  loaded as hostile input under the same 256 MiB cap doctor/repair
  apply (nested JSON refused, never a crash; fail-closed files
  refuse startup by name), every state file is saved by atomic
  replace through an exclusively created temporary file so a
  planted symlink is replaced rather than followed and a crash
  mid-save leaves the previous file whole, chunk files must be
  regular and within the maximum chunk size, and loaded peer
  announcements obey newest-wins under the known-peer cap.
  State-symlink hardening (2026-12-13,
  `tests/test_state_symlink_hardening.py`): presence is judged by
  `lstat` and state links are refused unfollowed, so a dangling
  symlink at a fail-closed file no longer fails it open, `doctor`
  reports such links instead of silence, a dangling `relay.json`
  link no longer mints a fresh identity, and `chunks/` as a
  symlink or plain file refuses startup and saving — outside
  chunks are never served as this shelf's and the save-time prune
  never deletes files in a directory a link names.
  CLI file-path hardening (2026-12-13,
  `tests/test_cli_file_paths_hardening.py`): output writes
  (`get --out`, `export-catalog`, `trust export`,
  `export-directory`) used `Path.write_bytes`, so a symlink
  planted at the output name was followed and its target
  destroyed, a FIFO there hung the command forever, and a
  directory raised a traceback; the capped input reads and `add`
  likewise hung on a FIFO, and `add` would read a device without
  end. Writes now open with `O_NOFOLLOW`/`O_NONBLOCK` and check
  the descriptor regular before truncating (overwriting a plain
  regular file stays allowed), inputs open non-blocking and must
  be regular files, and every failure is a named refusal.
  JSON-nesting hardening (2026-12-13,
  `tests/test_json_nesting_hardening.py`): every remaining JSON
  ingest site (peer answers, bundles, fetch lists, blocklists,
  backup manifests, relay bodies and answers, the address probe,
  PCP state, `relay.json`) now shares one 100-level nesting cap,
  so over-nested JSON — including a deeply nested value inside
  an otherwise valid entry — is a named refusal or a counted
  failed peer, never a `RecursionError` traceback; `relay.json`
  is size-capped before parsing. Key-file hardening
  (2026-12-13, `tests/test_keyfile_hardening.py`): `curator.key`/
  `node.key` are loaded and created through one hardened path —
  symlinks refused rather than followed (a dangling planted
  link no longer receives the fresh secret), non-regular and
  oversized files refused unread, loose modes tightened on
  load, and a new key published atomically at 0600 by hard link
  so racing first runs mint one key and nothing existing is
  ever replaced. Reputation-address canonicalisation
  (2026-12-13, `tests/test_reputation_canonical_address.py`):
  reputation was keyed by the address as written, so a peer shed
  its backoff by re-announcing the same endpoint respelled and a
  thousand query respellings evicted every real entry; the key is
  now the canonical endpoint and query-carrying addresses are not
  recorded (folding them onto the bare address would let a
  hostile announcement poison a healthy shelf). Derived-state hardening (2026-12-13,
  `tests/test_reputation_holdings_hardening.py`): `reputation.json`
  and `holdings.json` load as hostile input — reputation
  timestamps are no longer capped like counters (which had turned
  every loaded stamp into January 1970 and erased backoff at
  every restart), newest duplicates win, zero-observation and
  inconsistent entries are dropped or restored to agreement,
  score terms saturate so a planted counter cannot pin dialing
  order, unprintable addresses are not recorded, load scans are
  bounded, holdings junk placed first cannot consume the kept
  slots, cleaned-label collisions merge newest-per-field, and
  expired sightings drop on load instead of filling the caps.
  Capped-state load hardening (2026-12-13,
  `tests/test_capped_state_load_hardening.py`): `pending.json` and
  `holder_statements.json` were sliced to their kept caps before
  validation, so junk at the front of a copied shelf consumed every
  slot and the real pending manifest / holder statement behind it
  vanished at startup; the caps now apply after validation under a
  bounded scan, and a duplicate manifest later in `manifests.json`
  no longer replaces the first valid one for a work.
  Backup/restore hardening (2026-12-13,
  `tests/test_backup_hardening.py`): a manifest `created_at` far in
  the future no longer restores and then crashes the CLI before
  the doctor audit (refused before extraction, one day of skew);
  restored `reading.json` is owner-only like the keys and the
  chunks directory is never umask-writable; a state file or the
  `chunks` directory swapped for a symlink (or a FIFO) between
  inventory and read aborts the backup instead of archiving
  outside content; the inventory streams with a bounded skipped
  report, the size cap is decided before hashing, the entry cap
  is read from the zip tail before the central directory is
  parsed, and a target that appears or fills during extraction
  is never silently replaced. Catalog-text hardening
  (2026-12-13, `tests/test_catalog_text_controls.py`): signed
  catalog/collection text carrying terminal escape sequences or
  bidirectional overrides verified, synced, and printed raw in
  `search`/`list`; structural validation now refuses controls in
  every text field (Unicode spaces and joiners stay allowed,
  license/provenance/description may be multiline), invisible-only
  titles/names/tags are refused, `add_work` validates before
  touching the shelf, and the CLI sanitizes what it prints.
- [ ] Starter-commons tooling: import and curate a public-domain /
  open-license starter collection with provenance, ready for
  shelves to pin (the collection existing is software; enough
  shelves preserving it is adoption). Tooling done (2026-12-12):
  `commons build <collection> <file>` packages one collection as
  `cypherlibrary-starter-commons/1` — signed identity, works with
  license/provenance copied from their records (build refuses a
  blank license or provenance, an unknown/forked/superseded/empty
  collection, or a work with no verified record; not-held works
  warn), totals, and an embedded catalog bundle filtered to that
  collection (all its versions, one chosen record per work,
  vouched manifests; no bytes, keys, peers, holders, or key
  statements). `commons verify` checks a hostile package without
  touching a shelf (cap before parsing, unknown fields are
  problems, signatures/header/works/totals cross-checked);
  `commons adopt [--until]` refuses a problem package whole, else
  imports the catalog and pledges the collection, dialing
  nothing. Bundled seed collection done (2026-12-13): `commons
  seed` pins four short works written for CypherLibrary (LIV) and
  dedicated to the public domain (CC0 stated in each work; why
  copies keep a library alive in English and Portuguese, a
  volunteer's shelf guide, a short story) and publishes them as a
  signed collection under the operator's curator key,
  idempotently (a stale own starter collection is updated in its
  own series, never duplicated); identical bytes on every shelf,
  so work IDs match and deduplication works, and the seeded
  collection builds a verifiable commons package. Adversarial
  hardening pass done (2026-12-13, `tests/test_commons_hardening.py`):
  strict embedded-bundle validation (unknown fields, lying
  derived IDs, malformed empty sections, forked history,
  invisible license text, boolean totals, deeply nested JSON
  reported not crashed on, bounded refusal reports), adopt
  refuses a package the shelf has moved past or holds one fork
  branch of instead of pledging a different list than described,
  and seed preflights a blocked/revoked own key and a
  forked/duplicated starter collection before touching anything
  while repairing wrong-rights records and tampered chunks.
  Verify-budget hardening done (2026-12-15,
  `tests/test_commons_verify_budget.py`): the embedded sections
  are capped by what the package describes (one record/manifest
  per listed work, one collection per version up to the
  header's, each plus one so the first extra entry is named)
  and entries that cannot belong are refused before signature
  verification or Merkle recomputation — a one-work package
  carrying thousands of forged records/collections previously
  cost thousands of verifications before refusal, now only its
  own material is verified. Curated classics list done
  (2026-12-16, `cypherlibrary/classics.py`,
  `tests/test_classics.py`): `commons classics [--json]` prints
  thirteen public-domain classics — Portuguese-language works
  (Machado de Assis, José de Alencar, Euclides da Cunha, Lima
  Barreto, Eça de Queirós) and world literature in the original
  languages — each with a curation note and a stated rights
  basis (every author died in or before 1955, so a life-plus-70
  term has expired; a modern translation or edition may still
  be copyrighted, and the list says so). It is a list, not a
  collection: no text bundled, no download addresses, no shelf
  opened or created; the operator supplies copies with
  `add`/`add-many`/`fetch-list` and checks the edition in hand.
  Coverage check done (2026-12-16,
  `tests/test_classics_check.py`): `commons classics --check
  [--json]` compares the list against this shelf's catalog by
  stated title and author (accents and case aside, subtitle
  heads and full author names matched, title alone never
  enough) and reports each classic held, catalog-only, or
  missing with the matched records shown — a match is a
  catalog claim, not proof the bytes are the classic, and a
  translation under another title does not match. Publishing
  the held classics done (2026-12-16,
  `tests/test_classics_publish.py`): `commons classics
  --publish [--json]` signs the classics this shelf actually
  holds as one followable collection ("CypherLibrary
  Classics") under the operator's curator key — one held
  edition per classic in list order (original language
  preferred, else smallest work ID, other held editions
  reported skipped), catalog-only and missing classics left
  out and counted, included works pinned and un-declined,
  description honest about partial coverage ("X of 13") and
  the edition/translation check. Idempotent like `commons
  seed`: same held set signs nothing, holding more signs the
  next version of the same series; refuses before signing or
  pinning when no classic is held, the operator's key is
  blocked/revoked/rotated, or their classics collection is
  forked, duplicated, or renamed. The published collection
  packages with `commons build` like any other. The classics
  themselves are still not bundled — a shelf curates only
  copies its operator supplies and checks — so a great
  collection on a living shelf remains adoption, not
  software; the tooling side of this item is complete.
  Shelved for real (2026-12-16): every curated source copy
  was fetched, its own stated title/author/rights checked
  against the entry (the 1905 title page for Os Sertões),
  and its sha256/size pinned in the shipped fetch list, so a
  later fetch refuses different bytes; all thirteen classics
  (seventeen works, 24,018,751 bytes) were added to a shelf,
  signed as one "CypherLibrary Classics" collection,
  replicated to a second shelf, and served hash-identically
  from it after the origin was switched off. The publish
  report now states classics and works separately instead of
  "17 of 13".
- [~] A security-review package: protocol spec, threat model, and
  adversarial tests packaged so an independent reviewer can audit
  without reverse-engineering intent. (The independent review
  itself is post-1.0: only someone else can do it.) First slice
  done (2026-12-12): `docs/SECURITY_REVIEW.md` states the scope,
  the invariants claimed with the test file proving each, how to
  reproduce the checks, and the known limits; a deterministic
  mutation fuzzer (`cypherlibrary/fuzzing.py`,
  `scripts/fuzz_parsers.py`) attacks every hostile-input parser and
  signed-object verification, and its first run found and fixed two
  real crashes (non-string key-statement `kind` raising out of
  bundle import; unsupported ZIP version raising out of EPUB
  metadata/reader extraction). Coverage-guided fuzzing done
  (2026-12-13): the byte parsers keep a per-parser corpus (capped
  at 256 inputs) of mutants that reached a package line no earlier
  input reached, mutate from the corpus with occasional splicing,
  and report lines reached and corpus size — line coverage of this
  package only, in-process, still deterministic per seed.
  Reviewer's pass done (2026-12-14): every invariant and cited
  test file checked against the code; fixed a fuzz-coverage claim
  wider than the fuzzer (targets now enumerated, unfuzzed parsers
  named), scope that omitted the relay, release-archive
  verification, bulk import, and the non-constant-time Ed25519
  fallback, rate-limit claims that hid the off switch and the
  reader's exemption, a reporting process contradicting
  SECURITY.md, and stale v0.1 labels in SPEC/THREAT_MODEL/
  ADVERSARIAL_REVIEW. `tests/test_security_review_package.py`
  now fails when a cited test, module, or fuzz target drifts out
  of the package. Still missing: the independent review itself
  (post-1.0) — a self-review pass is not an audit, so this item
  stays [~].

## Post-1.0 — A living library

The original v1.0 definition, kept as the goal after the software
is complete. No date is promised for this: it depends on people,
not code.

- [ ] Many independent volunteer nodes across jurisdictions, syncing
  without any of them being load-bearing.

- [x] Release 0.1.1 (2026-12-17): the opt-in network connection,
  the premium reader redesign, and the hidden-client fixes ship as
  version 0.1.1 — corrected the same morning from an initial 0.1.0
  publication, because different software must never carry the same
  version or file name. Versioning discipline (patch for fixes,
  minor for features, major for breaks) is recorded in
  docs/RELEASE.md.
- [x] Automatic opt-in network connection in the reader: off by
  default, one switch ("Conectar à rede") to announce, discover
  (distributed discovery table with replaceable entry points,
  gossip introductions, manual peer/meeting-point/invite paths),
  serve within limits, and sync the catalog periodically from
  several peers in rotation, transitively (A -> B -> C proven in
  tests), with on-demand verified download. What remains post-1.0
  is people: a living volunteer network, reachable shelves behind
  carrier-grade NAT without an operator relay, and independent
  review.
- [ ] Independent security review of the protocol and reference code.
- [ ] A starter commons preserved by enough shelves that losing any
  ten changes nothing.
