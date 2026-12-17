# Security Review Package

This document packages what an independent reviewer needs to audit
CypherLibrary without reverse-engineering intent: the scope, the
invariants the code claims, where each invariant is tested, and how
to reproduce the checks. It is **not** an independent review — only
someone else can do that, and it remains a post-1.0 item. Nothing
here should be read as "audited" or "safe"; it is the material that
makes an audit possible, plus the honest limits in
[THREAT_MODEL.md](THREAT_MODEL.md) and
[ADVERSARIAL_REVIEW.md](ADVERSARIAL_REVIEW.md).

## Scope

In scope for review:

- The reference implementation in `cypherlibrary/` (Python 3.10+).
  The declared runtime dependency is the native Ed25519 library
  (`pynacl` in `pyproject.toml`/`requirements.txt`; the test runner
  in `requirements.txt` is development-only). When the native
  library is absent — the single-file `cypherlibrary.pyz` path —
  signing falls back to the standard-library-only `_ed25519.py`:
  same keys and signatures, slower and **not constant-time**, so
  that path is in scope and regular publishers should prefer the
  installed package.
- The wire/file formats in [SPEC.md](SPEC.md): works and chunks,
  signed catalog records and collections, peer announcements and
  directories, catalog bundles, starter-commons packages, fetch
  lists, signed blocklists, key statements, holder statements,
  backups, the relay registration/poll protocol, the
  punch-transport UDP request/fragment protocol, signed punch
  invites, rendezvous presences and sealed introductions, and
  the reproducible release archive verified by `release.py`.
- Every path that parses bytes from someone else: peer sync (HTTP,
  optionally TLS or a SOCKS5 proxy, including proxy and gateway
  replies), bundle/commons/directory/blocklist/fetch-list import,
  bulk folder import, punch-invite files, EPUB/PDF metadata and in-place text and
  image extraction, backup restore, release-archive verification,
  relay registration/poll bodies, punch-transport datagrams,
  rendezvous presence/introduction/proof bodies, and the local
  reader serving untrusted catalog metadata and accepting its progress form.
- Operator actions that change network exposure: `serve`
  (including `--via-relay`), `relay-serve`, `read` bound beyond
  loopback, `announce`, `map-port`/`unmap-port` (UPnP, NAT-PMP,
  PCP), `reflexive-address`, `punch-probe`,
  `punch-serve`/`punch-sync`, `punch-invite` (and its read-only
  inspection, `punch-invite-check`), and the rendezvous commands
  (`rendezvous-serve`, `rendezvous-announce`,
  `rendezvous-introduce`, `rendezvous-fetch`,
  `rendezvous-lookup`).

Module inventory, so a new module cannot silently fall outside
this package: `__init__.py`, `__main__.py`, `_ed25519.py`,
`backup.py`, `bulk.py`, `bundle.py`, `catalog.py`, `ccitt.py`,
`classics.py`, `cli.py`, `commons.py`, `debpackage.py`, `display.py`, `doctor.py`,
`drill.py`,
`epub_text.py`,
`fetchlist.py`, `fulltext.py`, `fuzzing.py`, `health.py`,
`holders.py`, `holepunch.py`, `httpserver.py`, `i18n.py`, `identity.py`, `jbig2.py`, `jpeg2000.py`,
`jpeg2000_decode.py`, `jpeg2000_tier1.py`,
`jpeg2000_wavelet.py`, `keystatements.py`,
`macospackage.py`, `metadata.py`, `network.py` (the reader's
opt-in network service: off by default, and only the exact
boolean true in its settings file turns it on; when on it
serves the shelf read-only under rate limits, announces a
signed expiring peer record, discovers candidates through
replaceable public meeting points and gossip, and syncs
under tight per-round budgets -- catalog replicates,
content fetches only for followed curators, the pinning
policy, pledges, or an explicit download; discovered
addresses are candidates only, everything ingested still
verifies by signature and hash, and private addresses
learned by gossip are not dialed unless the owner allows
the local network), `node.py`, `notes.py`, `pdf_text.py`, `peers.py`, `pledges.py`,
`policy.py`, `portmap.py`, `punchinvite.py`, `punchtransport.py`,
`ratelimit.py`,
`reachability.py`,
`reader.py`, `reading.py`, `relay.py`, `release.py`, `rendezvous.py`, `repair.py`,
`reputation.py`, `search.py`, `socks.py`, `starter.py`,
`statefile.py`, `stun.py`, `tls.py`, `trust.py`,
`winlauncher.py` (windowless Windows launch: loopback-only reader,
state file trusted only after an HTTP probe proves it, failures
logged to the shelf and shown, never silent), `winpackage.py`,
`work.py`. A test
(`tests/test_security_review_package.py`) fails when a module,
a cited test file, or a fuzz target is missing from this
document.

Out of scope: the anonymity properties of any proxy network a
shelf is routed through, the security of the operator's machine and
keys at rest beyond the file-permission and fail-closed behaviour
documented in [OPERATOR.md](OPERATOR.md), and whether any given
work's license/provenance claims are true — the software checks they
are present and signed, never that they are true.

## Invariants claimed, and where they are tested

| Invariant | Tests |
|---|---|
| A work is its hash: chunks verify individually and assembled bytes must hash to the work ID before anything is pinned or served as held; a tampered or poisoned manifest cannot replace a held work | `test_work.py`, `test_adversarial.py`, `test_fetch.py`, `test_node.py` |
| Catalog records, collections, signed notes (comments/reviews bound to a work hash, capped per work and per key, refused for unknown works), key statements, peer announcements and directories, holder statements, and blocklists are accepted only with a valid signature and structurally sane fields (types/bounds checked before the signature); a blocked or revoked curator's material is refused and purged | `test_catalog.py`, `test_collections.py`, `test_keystatements.py`, `test_trust.py`, `test_shared_blocklist.py`, `test_holders.py`, `test_peers.py`, `test_directory.py`, `test_signed_notes.py` |
| Hostile files (bundles, commons packages, directories, fetch lists, backups, release archives, native .deb packages, native macOS app bundles, native Windows packages) are size/count-capped before or during parsing, verified entry by entry, and import dials, pins, and fetches nothing beyond what the command states (a fetch-list `--apply` and a commons adopt do exactly the fetching/pledging they state, nothing earlier) | `test_bundle.py`, `test_commons.py`, `test_commons_hardening.py`, `test_directory.py`, `test_fetchlist.py`, `test_backup.py`, `test_backup_hardening.py`, `test_release.py`, `test_release_hardening.py`, `test_bulk.py`, `test_debpackage.py`, `test_macospackage.py`, `test_winpackage.py` |
| Hostile EPUB/PDF bytes are parsed under byte/text/count caps, DTDs and archive escapes are refused, nothing is extracted to disk, and extracted text is escaped, raster images are magic-checked or re-encoded, and SVG is served only as a sanitized rebuild before the reader serves them | `test_metadata.py`, `test_pdf_metadata.py`, `test_epub_text.py`, `test_pdf_text.py`, `test_epub_images.py`, `test_pdf_images.py`, `test_reader.py` |
| The fuzzed parsers refuse mutated garbage in their documented way (no crash found at the seeds run; sampling is not proof): coverage-guided mutation fuzzing of the byte parsers and signed-object verification enumerated under Reproduce below — backup restore, relay, gateway/proxy replies, release verification, HTTP handling, punch-transport datagrams, and rendezvous bodies are **not** fuzz targets and rely on their unit/hardening tests | `test_fuzz_parsers.py`, `scripts/fuzz_parsers.py` |
| JSON nested past 100 levels is refused at every ingest site (peer answers, bundles, commons, directories, fetch lists, blocklists, backup manifests, relay bodies/answers, probe, PCP state, `relay.json`, state files) as that surface's named refusal, never a parser or canonicalisation `RecursionError`; `relay.json` is size-capped before parsing | `test_json_nesting_hardening.py`, `test_statefile_hardening.py`, `test_commons_hardening.py`, `test_reading_hardening.py`, `test_directory.py` |
| The reader's network connection is opt-in and off by default (corrupt or planted settings stay off; off opens no socket and creates no node key), disconnecting stops announcing, serving, and syncing, automatic rounds cap new curators, items, and fetched bytes, and a cumulative download ceiling refuses further automatic fetching | `test_network.py` |
| Learning an address never dials it; syncing known peers refuses loopback/private/reserved literal addresses by default, including through a proxy; a dead proxy never falls back to a direct connection | `test_peers.py`, `test_socks.py`, `test_proxy_fetch_check.py`, `test_reachability.py` |
| Peer serving and the relay are rate-limited per client and globally **by default** (loopback clients exempt on a shelf; `--no-rate-limit` turns it off for trusted networks), handler concurrency is capped on shelf, relay, and reader alike, the reader itself is not rate-limited, and plain HTTP beyond loopback warns; TLS material that is unusable refuses to serve instead of falling back, self-signed reuse judges SAN coverage by exact entry and re-tightens loosened key permissions, and the fingerprint read is bounded to a regular file | `test_ratelimit.py`, `test_tls.py`, `test_tls_auto.py`, `test_tls_hardening.py`, `test_http_server_hardening.py`, `test_relay.py`, `test_relay_hardening.py` |
| Port mapping is an explicit operator action with a bounded lease and unprivileged ports only; gateway replies are believed only when they match the request (address, nonce/echoed fields), and a mapping is never stolen. Reflexive address discovery (`reflexive-address`) is likewise explicit with no default server; a STUN reply is believed only from the resolved server asked, echoing the magic cookie and 96-bit random transaction ID, length-exact and attribute-bounded under a size cap, invalid replies ignored and counted, and the answer is never announced as a shelf address. The UDP hole-punch probe (`punch-probe`) is likewise explicit with no default peer, a capped window/rate and tiny fixed-shape probes; only datagrams from the exact peer address/port with the exact shape (and agreed token hash, when given) count, everything else is ignored and counted, received probes are never answered (no reflector/amplifier), and multicast/unspecified/broadcast peers are refused. Integrated punch transport (`punch-serve`/`punch-sync`) serves only the exact peer named, only the five read-only shelf paths, and no fragments before a stateless challenge cookie proves return-routability (a spoofed source cannot trigger a fragmented answer); a wrong/absent agreed-token proof gets silence, validated requests are rate-limited, bodies/fragments/retransmits are capped, malformed datagrams are ignored and counted, the syncing side's idle keepalive probes are the same never-answered probe shape, and it verifies through a loopback-only bridge exactly as HTTP sync. Signed punch invites (`punch-invite`, `punch-invite --reply-to`, `punch-sync --invite`, `punch-serve --invite`, `punch-serve --reader-invite`, `punch-sync --own-invite`) are exact-field, size-capped, signature-verified, and refused when expired/future-dated/overlong or naming a multicast/unspecified/broadcast literal address, all before any datagram; reading one dials and resolves nothing, conflicting peer/`--token` arguments are errors never overrides, `punch-invite-check [--expect-inviter KEY]` applies the same refusal while dialing/resolving nothing and opening or creating no shelf, printing inviter/address/window and refusing an expected-key mismatch, and `punch-sync --invite <file> --expect-inviter KEY` enforces the same expectation at dial time (mismatch refused before any datagram; malformed expectation, or the flag without `--invite`, a usage error before the file is read), and `punch-serve --reader-invite <file> --expect-inviter KEY` enforces the same expectation for a reader-issued invite naming the reader's address (peer and token from the file, no hand-copied peer; mismatch refused before any socket or datagram; malformed expectation, the flag without `--reader-invite`, or a peer/`--token`/`--invite` beside `--reader-invite` a usage error before the file is read), and `punch-sync --own-invite <file> <host:port>` presents the token from the reader-issued file (serving peer still named by hand; `--invite`/`--token`/`--expect-inviter` beside it and a missing server address usage errors before the file is read, hostile/expired own invite refused before any datagram), and `punch-invite <host:port> <file> --reply-to <received-file> [--expect-inviter KEY]` answers a received invite with a counterpart signed by the answerer's key naming the answerer's address and reusing the received token (received invite verified first, refused writes nothing; expectation mismatch refused before writing, malformed or reply-less expectation a usage error; counterpart never outlives the answered invite — default expiry is its expiry, `--minutes` past the remaining window refused never capped; holding the received file already meant holding its bearer token, so a counterpart grants no new power but is another bearer copy until expiry); the file is written owner-only (0600) as a bearer secret, and the token is never printed | `test_portmap.py`, `test_natpmp.py`, `test_pcp.py`, `test_stun.py`, `test_holepunch.py`, `test_punchtransport.py`, `test_punch_keepalive.py`, `test_punch_invite.py`, `test_punch_invite_check.py`, `test_punch_sync_expect_inviter.py`, `test_punch_serve_reader_invite.py`, `test_punch_sync_own_invite.py`, `test_punch_invite_reply_to.py` |
| Local state that fails to parse fails closed where reverting would widen trust (policy, declined list, trust list, key statements, pledges), and derived/personal data (full-text index, reading state, display settings, reputation, holdings sightings) is never signed, synced, or bundled; a hostile `display.json` (extra fields, wrong types, CSS-shaped values) falls back to defaults whole, only allowlisted words mapping to fixed stylesheet classes; holder/health claims are shown but never counted as copies | `test_policy.py`, `test_pledges.py`, `test_reading.py`, `test_reading_hardening.py`, `test_reader_display.py`, `test_statefile_hardening.py`, `test_state_symlink_hardening.py`, `test_fulltext_index.py`, `test_reputation.py`, `test_reputation_holdings_hardening.py`, `test_health.py`, `test_holders.py` |
| Key files are hostile until proven otherwise: symlinks/non-regular/oversized key files are refused, creation is atomic at mode 0600 and never replaces an existing key, and the reader refuses a rebound Host header on loopback and guards its progress and display forms with a per-process token | `test_keyfile_hardening.py`, `test_reader.py`, `test_reader_host_guard.py`, `test_reading.py` |
| A rendezvous server cannot forge a presence (signed by the curator key; rollback/conflicting reposts refused, exact-key lookup, no listing) or read an introduction (the reader's invite sealed to the encryption key the signed presence vouches for; tampered envelopes do not unseal), and hands introductions only to the targeted key proving itself with a fresh signed single-use proof, consuming the queue; tables/queues/bodies capped, requests rate-limited, everything in memory | `test_rendezvous.py` |
| A relay cannot forge what it carries (answers still verify by signature/hash at the peer), peer paths are allowlisted, and a shelf id derives from its secret so another secret cannot claim it after a prune or restart | `test_relay.py`, `test_relay_hardening.py`, `test_relay_shelf_id.py` |
| The curated classics list (`commons classics`) is data, not a download: every listed author died in or before 1955 (life-plus-70 expired), each entry states its rights basis with the modern-translation/edition warning, no entry carries a download address, and printing the list opens or creates no shelf and dials nothing. `commons classics --check` only compares the list against this shelf's catalog (held / catalog-only / missing, matched by stated title and author, accents and case aside; title alone never matches) and dials, pins, and changes nothing — a match is a catalog claim, not proof the bytes are the classic. `commons classics --publish` signs only the held matches (one edition per classic, in list order; catalog-only and missing classics counted and left out) as a followable collection under the operator's key, pins the included works, is idempotent for the same held set, and refuses before signing or pinning anything when no classic is held, the operator's key is blocked, revoked, or rotated away on this shelf, or their own classics collection is forked, duplicated across series, or renamed; the signature proves the curator's claim, not that the bytes are the classic. The shipped `classics-fetch-list.json` pins every curated source copy by sha256 and size to the copy fetched and edition-checked on 2026-12-16, so a fetch returning different bytes fails the pin instead of being signed | `test_classics.py`, `test_classics_check.py`, `test_classics_publish.py`, `test_classics_fetch_list.py` |
| Bad days are rehearsed, not assumed: shelf audit/repair, backup/restore with hash verification (future-dated manifests refused before extraction, private files owner-only, mid-backup symlink swaps abort, entry cap read from the zip tail before parsing), and mass-node-loss / key-compromise drills with structured step results | `test_doctor.py`, `test_repair.py`, `test_backup.py`, `test_backup_hardening.py`, `test_drill.py` |

## Reproduce the checks

```sh
.venv/bin/python -m pytest -q            # full test suite
.venv/bin/python scripts/demo.py          # end-to-end core promise
.venv/bin/python scripts/fuzz_parsers.py  # deterministic mutation fuzz
.venv/bin/python -m cypherlibrary drill   # bad-days rehearsal
```

Fuzz targets, enumerated so the coverage claim cannot drift:
byte parsers `verify_commons`, `parse_directory`,
`parse_fetch_list`, `extract_epub_metadata`, `extract_epub_text`,
`extract_pdf_metadata`, `extract_pdf_text`,
`parse_jpeg2000_header`, `parse_jpeg2000_packets`,
`decode_jpeg2000`; signed-object
verification for `CatalogRecord`, `Collection`, `KeyStatement`,
`PeerAnnouncement`, `PeerDirectory`, `HolderStatement`,
`Manifest`, `SignedNote`; plus bundle import (`import_bundle`, at a tenth of
the iterations) and `parse_blocklist`. Anything not named here
is not fuzzed.

The fuzzer is deterministic (`--seed`, `--iterations`): the same
seed always produces the same mutations, so any failure reproduces
exactly and prints the offending sample. The byte parsers are fuzzed
coverage-guided: a mutant that reaches a package line no earlier
input for that parser reached is kept in that parser's corpus
(capped at 256 kept inputs) and mutated further, sometimes spliced
with another kept input, and the run reports the package lines
reached and the corpus size. Coverage is line coverage of this
package only, measured in-process — no branch or native coverage —
and it shows the fuzzed parsers refused the sampled garbage
without crashing, not that they are correct or that unfuzzed
parsers refuse anything. Its first run (2026-12-12)
found two real crashes — a key statement with a non-string `kind`
raising `TypeError` out of bundle import, and an EPUB claiming an
unsupported ZIP version raising `NotImplementedError` out of
metadata/reader extraction — both fixed, with regression tests in
`test_fuzz_parsers.py`.

## Known limits a reviewer should not have to discover

- "Uncensorable" is not absolute: if no node keeps a work, it
  disappears. There is no central delete switch, and each volunteer
  chooses what their own node hosts.
- Spam resistance is local and per-key (blocklist, shared lists by
  previewed choice, rate limits, local reputation). A spammer can
  mint a new key; there is no global reputation and no proof of
  storage or replication incentive.
- Encryption is available (TLS serving, pinned self-signed
  certificates, SOCKS5 routing) but is not the default for every
  shelf; TLS hides content, not that two addresses talked.
- One NAT can be traversed by port mapping (UPnP/NAT-PMP/PCP),
  and UDP hole punching exists as a first slice, not standing
  reachability: an explicit probe (`punch-probe`), integrated
  punch transport carrying shelf traffic (`punch-serve`/
  `punch-sync`, no fragments before the challenge cookie proves
  return-routability), signed punch invites, and rendezvous
  introductions for shelves that opt in. Both operators must
  still run at roughly the same time inside the window, nothing
  keeps a mapping alive past it, endpoint-dependent (symmetric)
  and carrier-grade NAT may still defeat it, it serves one peer
  and one answer at a time with sequential fetching, and the
  UDP path is neither anonymity nor encryption (the token only
  filters who may ask; catalog and chunks are readable on the
  path, signatures/hashes protect integrity). A shelf
  carrier-grade NAT defeats can serve through
  a token-gated relay (`relay.py`, `tests/test_relay.py`): the
  relay sees and can withhold what it carries, but forged answers
  fail signature/hash verification at the peer, peer paths are
  allowlisted and rate-limited by default, handler threads and socket
  inactivity are bounded, hostile field types are refused, and a
  shelf id is derived from its secret and cannot be claimed
  with another secret after an idle prune or relay restart
  (atomically written,
  owner-only `relay.json`).
- The reader extracts EPUB/PDF text and raster images under caps;
  it is not a layout engine, and PDF JPEG 2000 images decode
  only in the subset jpeg2000_decode names (LRCP/RLCP
  progression, no POC, packed headers, tile-header overrides,
  segment-splitting code-block styles or JP2 palette/component
  mapping; the rest is not listed) and JBIG2 as generic regions, MMR or arithmetic-coded with typical prediction and the extended template, plus arithmetic- and Huffman-coded symbol dictionaries/text regions with refined instances, refinement/aggregate dictionary symbols in either coding, pattern dictionaries/halftone regions and generic refinement regions with typical prediction (CCITT fax
  scanned pages and one-bit image-mask stencils are, under the
  same caps; JBIG2 segment parsing is bounded by the stated
  page size and unsupported segment machinery is refused by
  name; a
  stencil's fill colour is not recovered).
- The standard-library Ed25519 fallback is not constant-time
  (see Scope); timing side channels against a publishing shelf
  on that path are not defended.
- The local reader is not rate-limited and binding it beyond
  loopback publishes held works to whoever can reach it; it is
  a personal reader, not a public server. Peer serving's rate
  limits can likewise be switched off (`--no-rate-limit`).
- Backups are unencrypted; a backup containing keys is as sensitive
  as the keys. Manifest hashes prove consistency, not authenticity.
- Record dates are signer-asserted, so rotation cannot stop a
  backdated forgery from a leaked key; revocation is the compromise
  tool, and shelves that never meet the statement never learn it.

## Reporting a finding

Follow [SECURITY.md](../SECURITY.md): report privately through
the maintainers' usual contact channel before publishing
details, with the invariant violated and the smallest input
that violates it. No private channel is named in this
repository, so if you do not already have one, open an issue
whose title says only that you have a security finding and wait
for a reply before posting any detail — do not put a working
reproducer in a public issue first. A reproducer against the
fuzzer's seed/iteration format is especially welcome.
