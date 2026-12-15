# Adversarial Review — ingest hardening (2026-12-11)

A self-review of the v0.1 code, attacking it the way a hostile or
buggy peer would. Every finding below was reproduced against the
published code before being fixed; `tests/test_adversarial.py` locks
each fix in. This is an internal review, not an independent security
audit — that remains a post-1.0 roadmap item (the
independent review itself; v1.0 is complete software).

## Findings, fixed in this batch

1. **Manifest poisoning (serious).** Sync stored a peer's manifest
   for a work and pinned the work as soon as the listed chunks were
   present, without checking that the chunks assemble into that work
   ID. A peer could sign its own record claiming a victim work's ID
   with a different Merkle root, serve chunks that hash individually
   but assemble into garbage, and every syncing node would overwrite
   its good manifest and pin the garbage — a work it already held
   intact became unreadable. Fix: chunks are fetched into staging,
   the assembled bytes must hash to the work ID before anything is
   stored or pinned, staged garbage is discarded, and a work already
   held and verified is never re-fetched or replaced.
2. **Type confusion crashed search.** Records were accepted on
   signature alone, so a validly signed record with a numeric title
   or tags as one string was replicated everywhere and crashed local
   search on every accepting node. Fix: structural validation (types,
   field bounds, ID formats, count consistency) runs before signature
   checking; `verify()` includes it for records and collections.
3. **Unbounded fields were a storage-exhaustion vector.** A 5 MB
   title or a 200,000-entry collection was accepted, stored, and
   replicated. Fix: generous but finite caps on every field, tag
   count, collection size, work size (4 GiB), chunk size (16 MiB),
   and chunk count; manifests must list exactly as many chunks as
   their size and chunk size imply.
4. **One malformed manifest crashed HTTP sync.** Parsing raised
   `KeyError`/`ValueError` outside the caught exception type, so a
   single bad entry aborted the whole sync. Fix: manifest parsing
   raises only `IntegrityError`, catalog entries are refused one by
   one, and HTTP responses are size-capped (catalog and per-chunk).
5. **Corrupt local state crashed or poisoned loading.** A torn
   `records.json` crashed startup; chunk files were trusted by file
   name. Fix: loading skips entries that no longer verify, re-hashes
   chunk files, and ignores non-hex chunk file names.
6. **No disk budget.** The default pin-everything policy let any
   synced peer fill a volunteer's disk with valid chunks. Fix:
   optional `max_storage_bytes` budget on the node; works that would
   exceed it are skipped and counted in the sync report. The default
   remains unlimited, so operators should still pin selectively.
7. **Serving invalid state crashed `/catalog`.** A structurally
   invalid manifest in local state made the catalog endpoint raise
   for every peer. Fix: the endpoint filters out invalid entries.

## Reviewed, not yet fixed (known limits)

- **Catalog spam volume.** Caps bound each record, but a peer can
  still offer up to 100,000 records per sync and mint unlimited
  curator keys. First slice done (2026-12-12, `tests/test_trust.py`):
  a local curator blocklist (`trust block <key>`, persisted
  fail-closed in `trust.json`) refuses a known spammer's records
  and collections at sync and bundle import, purges the ones held,
  and drops pending partials nobody else vouches for. Still
  missing: any defence against a flood from fresh
  keys beyond ingest caps and pinning policy — blocking is per-key
  and local, by design, not a protocol ban. Fresh-key budget added
  (2026-12-14, `tests/test_new_curator_budget.py`): per sync, newly
  accepted records/collections from curator keys this shelf has
  never seen are capped (default 256 new keys and 10,000 items
  combined; `--max-new-curators-per-sync` /
  `--max-new-curator-items-per-sync`, 0 = known curators only,
  -1 = no limit). Known curators — material held, named in the
  pinning policy, followed/pledged by follow ID, or named successor
  of a known curator — are exempt from that budget, and
  duplicates/forgeries consume nothing. Per-curator item budget
  added (2026-12-14, `tests/test_curator_item_budget.py`): the
  fresh-key budget left every known or once-admitted curator
  uncapped up to the 100,000-record per-sync cap, so now each
  curator key, known or not, may add at most 10,000 newly accepted
  records/collections combined per sync
  (`--max-items-per-curator-per-sync`, 0 = no new items from any
  curator, -1 = no limit; no exemption for policy-named or pledged
  curators, because deferral is not refusal). Both budgets are
  checked before either is consumed, and a deferred item is
  counted once — fresh-key fields when that budget defers it, else
  `deferred_curator_items` / `deferred_curators` — so the counts
  sum to the total deferred. Excess is deferred, not rejected:
  counted in the sync report (`deferred_new_curator_items`,
  `deferred_new_curators`, `new_curators`,
  `deferred_curator_items`, `deferred_curators`), not stored, and
  never wanted for fetching, so a deferred record cannot drive
  pinning. The defaults are sized for bootstrap — a fresh shelf
  syncing a real starter commons sees every curator as new, and a
  commons fits in one round; a larger catalog continues over the
  next syncs in slices. Honest limit: these are per-sync rate
  limits, not cumulative caps or bans. A second sync admits the
  next slice from every curator plus a fresh slice of new keys,
  so an operator who re-syncs blindly still takes the flood in
  slices; the report is the decision point — block keys, pin by
  curator, or set a budget to 0 first. Bundle-import intake
  budget added (2026-12-14, `tests/test_bundle_import_budget.py`):
  bundle import was the unbudgeted hole left beside the sync
  budgets — reproduced with one bundle carrying 60 records from
  one fresh curator plus 300 from 30 more fresh keys, all stored
  with their manifests, scaling to the 100,000-record /
  10,000-collection section caps in a single explicit import.
  Importing a file is an explicit operator act, but the file may
  have been handed over by anyone, so `import_bundle` now carries
  the same two budgets per import (256 never-seen keys / 10,000
  new items from them / 10,000 new items per curator key; CLI
  `import-catalog --max-new-curators` /
  `--max-new-curator-items` / `--max-items-per-curator`, 0/-1 as
  on sync): only newly accepted items count, duplicates,
  forgeries, and blocked/revoked material consume nothing, both
  budgets are checked before either is consumed, excess is
  deferred and counted once in the import report, and a deferred
  record's manifest is not kept (no admitted voucher;
  `deferred_manifests`) unless another admitted record vouches
  for the same work. Re-importing admits the next slice. Key
  statements, peer announcements, and holder statements stay
  unbudgeted under their own caps — a revocation must never wait
  behind a flood. Honest limit: a per-import rate limit, not a
  cumulative cap or a ban; blindly re-importing admits a flood in
  slices, and -1 takes a file whole on the operator's say-so.
  Per-sync fetch-byte budget added (2026-12-14,
  `tests/test_fetch_byte_budget.py`): the item budgets bounded
  catalog growth but not download size — reproduced with 20 works
  of 300 kB all fetched and pinned in one sync, scaling to 10,000
  admitted works of up to 4 GiB each under the default pin policy
  with no disk budget. Now newly fetched verified chunk bytes are
  capped per sync (default 2 GiB, `--max-fetch-mb-per-sync`;
  0 = catalog only, -1 = no limit), checked per candidate
  manifest before any chunk is asked so candidate retries cannot
  overshoot; a work whose missing chunks would exceed the
  remaining budget is deferred whole (record kept, nothing
  fetched, counted as `deferred_fetch_works` /
  `deferred_fetch_bytes`) while smaller works proceed, a pending
  partial pays only for its missing chunks, and poisoned-manifest
  bytes still count. Honest limit: a per-sync rate limit, not a
  cumulative cap — re-syncing fetches the next slice, a work
  larger than the budget needs it raised, and the disk budget
  remains the cumulative bound.
- **Chunk withholding / replication health.** Fetching is now
  resumable and multi-peer (2026-12-12, `tests/test_fetch.py`): one
  peer withholding a chunk no longer blocks a work other peers can
  complete, and partial progress is kept under pending caps.
  Replication health first slice done (2026-12-12,
  `tests/test_health.py`): sync records served sightings (seen
  serving verified chunks — counted) apart from claimed sightings
  (offered a manifest — never counted, and a fresh claim cannot
  refresh a stale served sighting, so a withholding shelf cannot
  keep its "copy" alive by listing the manifest); sightings expire
  after 30 days, attach only to record-known works, and are capped.
  `health` surfaces orphans/at-risk works. Remaining limit: counts
  are sources seen by address/name, not proven independent nodes —
  Sybil addresses inflate them, partial sources count as sources,
  and unmet shelves are invisible. Preservation pledges done
  2026-12-12 (`tests/test_pledges.py`): a local, unsigned,
  fail-closed commitment to a collection that binds sync pinning
  over policy/declined and refuses `unpin` while active, with
  keeping/incomplete/unknown/forked/expired status. Remaining
  limit: it binds only this shelf and proves nothing to anyone
  else; disk budget, blocklist, and revocation still apply.
  Holder statements done 2026-12-12 (`tests/test_holders.py`):
  reproduced first (a work held two hops away reported orphan with
  no claimed holder), then signed, expiring holder statements
  under the node key, relayed on sync (`GET /holders`) and in
  bundles, feeding claimed holders only. Forged/expired/
  future-dated/structurally invalid statements refused, replay of
  an older statement cannot resurrect dropped works, 20 Sybil
  claims leave `known_copies` at zero, storage capped (256
  statements × 1,000 works). Publishing is explicit opt-in — the
  statement reveals what a shelf holds to everyone gossip
  reaches. Remaining limit: a claim is a lead, not evidence; a
  shelf that never publishes stays invisible beyond its partners,
  and statements list at most 1,000 works.
- **Curator key revocation and rotation.** Done 2026-12-12
  (`tests/test_keystatements.py`): reproduced first (junk signed
  with a leaked key synced and pinned with no signed way to kill
  the key), then signed key statements — `key revoke`/`key rotate`
  — gossiped on sync and in bundles, applied before the records
  travelling with them, persisted fail-closed. Revocation is
  terminal, purges and refuses everything the key signed;
  rotation keeps material dated up to the statement and
  refuses/purges later-dated material; future-dated and stale
  statements are refused; signing with a dead key is refused.
  Remaining limits: whoever holds the key can sign a statement
  (thief included; first to arrive wins), record dates are
  signer-asserted so backdated junk survives a rotation, shelves
  that never meet the statement never learn it, and there is no
  pre-committed successor/recovery key yet.
- **Rights-metadata abuse.** Signatures prove who claimed a license
  or provenance, not that the claim is true. The defence remains
  plural records and followed curators, stated in the threat model.
  Starter-commons tooling done 2026-12-12 (`tests/test_commons.py`):
  `commons build` refuses to package a collection whose works
  state no license or provenance, `commons verify` cross-checks a
  hostile package (signatures, header, works, totals; unknown
  fields and smuggled peers/holders/key statements are problems)
  without touching a shelf, and `commons adopt` refuses a problem
  package whole before importing and pledging. Dedicated
  adversarial pass 2026-12-13 (`tests/test_commons_hardening.py`),
  reproduced first: a falsy non-list bundle section verified
  clean then failed mid-adopt leaving a partial import;
  deeply nested JSON crashed verify; boolean totals passed as 1;
  unknown fields and lying derived IDs inside embedded entries
  were silently filtered; a zero-width license counted as
  stated; adopting a superseded or fork-branch package pledged
  a different list than described; seeding a forked starter
  collection silently started a second series, seeding with a
  blocked own key left works pinned behind the refusal, and
  wrong-rights records or tampered chunks counted as already
  seeded. All fixed: strict embedded-entry validation, bounded
  reports, adopt refuses moved-past/fork-branch packages, seed
  preflights key and collection state before touching anything
  and repairs records/bytes instead of waving them through.
  Remaining limit: presence and signature are verified, truth is
  not, and the bundled seed is four original works, not yet a
  curated collection of classics.
- **Reading-state poisoning.** `reading.json` is local and never
  synced, but it travels in backups and copied shelves. Dedicated
  pass 2026-12-13 (`tests/test_reading_hardening.py`), reproduced
  first: deeply nested JSON crashed the reader (RecursionError),
  an oversized file was parsed whole, finished-at-3% and
  far-future timestamps loaded as written (one planted entry
  pinned to the top of "Continue reading" forever), an older
  duplicate later in the file rolled progress back, control
  characters survived in notes, and saving followed a symlink
  planted at the predictable `reading.json.tmp`, overwriting its
  target and leaving `reading.json` itself a symlink; a failed
  save left memory claiming progress disk did not hold. All
  fixed: size cap before parsing, nested JSON refused, exact
  fields with status/percent agreement, future-skew bound,
  newest duplicate wins, notes cleaned, exclusively created 0600
  temporary file renamed over, rollback on save failure.
  Remaining limit: whoever can write the shelf directory can
  replace the file outright, as they can the shelf itself.
- **Shelf-state poisoning.** The same pass then turned on the node's
  own state (`tests/test_statefile_hardening.py`), reproduced
  first: deeply nested JSON in any state file crashed startup with
  RecursionError — the fail-closed files included, instead of their
  named refusal — an oversized state file was parsed whole, saving
  followed a symlink planted at `records.json` and overwrote its
  target, an oversized chunk file was read whole before rejection,
  a chunk symlink to a file outside the shelf loaded and served, a
  dangling chunk symlink would have been written through on save,
  an older peer announcement later in `peers.json` rolled a peer
  back to a stale address, the known-peer cap did not apply to a
  loaded file, and doctor/repair/full-text-index crashed the same
  nested way (the index also saved through a predictable temporary
  name). All fixed through one shared helper (`statefile.py`):
  256 MiB cap before and during the read, nested JSON refused as a
  plain error, atomic replace through an exclusively created
  temporary file, chunk files regular and size-bounded, newest
  announcement wins under the known-peer cap. Remaining limit:
  whoever can write the shelf directory can replace a state file
  outright, as they can the shelf itself; a state file at the cap
  is still parsed into memory, so the cap is a bound, not a
  streaming parser.
- **State-file symlinks, second pass.** The first pass fixed saving
  through a planted link, but loading still judged presence with
  `Path.exists()` and opened state by path after a following
  `stat` (`tests/test_state_symlink_hardening.py`), reproduced
  first: a dangling symlink at `trust.json` or
  `key_statements.json` looked like no file at all, so the
  fail-closed files failed open (nobody blocked, no curator
  revoked) and `doctor` reported nothing; a link to an empty trust
  list outside the shelf was followed and trusted; a dangling
  `relay.json` link silently minted a fresh relay identity; and
  `chunks/` as a symlink was followed both ways — outside chunks
  loaded and served, then the save-time prune deleted every
  64-hex file in the target directory the shelf did not hold.
  Fixed: presence by `lstat` everywhere on this surface, the
  shared reader refuses a symlink unfollowed and opens
  `O_NOFOLLOW`/`O_NONBLOCK` with an `fstat` re-check (a FIFO swap
  cannot hang a load; `reading.json` now uses the same reader),
  `doctor` reports dangling state links and never inventories
  through a `chunks/` link, and the node refuses to start or save
  while `chunks/` is not a plain directory. Remaining limit:
  whoever can write the shelf directory can still replace state
  outright, as they can the shelf itself.
- **JSON nesting everywhere else.** The state-file pass left the
  other ingest sites parsing on their own, and a later audit
  (`tests/test_json_nesting_hardening.py`) reproduced the same
  `RecursionError` traceback in the fetch-list and shared-
  blocklist parsers, catalog-bundle import, backup-manifest
  restore, the PCP mapping state, the reachability `/info`
  probe, relay request bodies and `relay.json`, and a peer
  catalog (counted as a failed peer, then re-raised as
  `RecursionError` when it was the only peer); a value nested a
  few hundred levels inside an otherwise valid peer-directory
  entry parsed, then crashed the `asdict` deep-copy behind
  verification. `relay.json` was also read unbounded. All fixed
  through one shared depth-capped parser (100 levels, checked
  iteratively after parsing, parser stack exhaustion converted
  to the same refusal) used by every JSON ingest site, so
  over-nested JSON becomes each surface's named error, a
  not-a-shelf probe, a counted failed peer, or a relay 400;
  `relay.json` is size-capped at 64 KiB and refused unread past
  it. A relay answer that is not a JSON object is likewise a
  failed request now, not a crash in the poll loop. Remaining
  limit: within the size caps a large shallow document is still
  parsed whole into memory.
- **Key-file creation and loading.** Following the state-file
  pass, an audit of `curator.key`/`node.key` handling
  (`tests/test_keyfile_hardening.py`) reproduced: a dangling
  symlink planted at `curator.key` received the fresh secret at
  its target (creation was `write_text` then `chmod`, so the
  secret also sat at the umask's mode until the chmod landed,
  and forever if it failed silently); reading an existing key
  followed symlinks and read unbounded, so a FIFO would block
  and a planted link could make the shelf sign with a key the
  planter holds; two racing first runs could overwrite each
  other's key; `doctor` skipped a dangling link entirely; a
  malformed key crashed `collection update` with a traceback.
  Fixed through one shared loader/creator in `identity.py`:
  symlinks and non-regular files refused, 4 KiB cap, loose
  modes tightened on load (doctor reports instead), creation
  via an exclusively created 0600 temporary file published by
  hard link so nothing existing is ever replaced and racing
  first runs share one key. Remaining limit: whoever can write
  the shelf directory can still replace a key outright, and a
  key deliberately symlinked from a vault must now be copied in.
- **Derived observation state (`reputation.json`, `holdings.json`).**
  Both are local-only and never gossiped, but they travel in
  backups and copied shelves. Dedicated pass 2026-12-13
  (`tests/test_reputation_holdings_hardening.py`), reproduced
  first: reputation timestamps were capped like counters on load,
  so every real epoch time became January 1970 — backoff never
  survived a restart and freshness ordering compared equal
  stamps; an older duplicate address later in the file rolled a
  peer back; a thousand zero-observation entries with fresh
  stamps evicted every real entry at the cap; field combinations
  the writer can never produce (failure streak longer than the
  failures counted, failure time with no failure) loaded as
  written; a counter at its cap pinned dialing order through
  hundreds of thousands of contrary observations; addresses
  carrying bidi/C1 characters were recorded and printed by
  `reputation list`; the load scan was unbounded (300k entries
  cost ~6 s of URL parsing at startup). In holdings, the caps
  were sliced before validation, so junk work IDs or holders
  placed first consumed every slot and dropped the real
  sightings after them; labels that clean to the same string let
  an older sighting overwrite a newer one; expired sightings
  loaded and filled the caps, refusing new works. All fixed:
  timestamps validated as timestamps, newest duplicate wins,
  no-observation entries dropped, inconsistent fields restored
  to agreement, every score term saturates, unprintable
  addresses not recorded, bounded scans that skip junk without
  consuming kept slots, cleaned-label collisions merge
  newest-per-field, expired sightings drop on load (and recording
  prunes before refusing at the cap). Saving and label cleaning
  were already sound — both files save through the state-file
  atomic replace, labels were already stripped of control/bidi
  characters — and a test now locks the planted-symlink save in
  for these two files. Remaining limit: whoever can write the
  shelf directory can replace either file outright, and plausible
  fresh entries within the caps are indistinguishable from real
  observations; the damage is bounded to dialing order, backoff,
  and health counts, never to verification. Follow-up pass
  2026-12-13 (`tests/test_reputation_canonical_address.py`),
  reproduced first: the reputation key was the address as
  written, so a peer in backoff shed it by re-announcing the
  same endpoint respelled (host case, trailing dot, default
  port, `127.1` for `127.0.0.1`, dot segments), and a thousand
  query-string respellings of one address filled the capped file
  and evicted every real entry. The key is now canonical (one
  spelling per endpoint, IP literals written as the address they
  name, path prefixes canonicalised but genuinely different
  prefixes kept apart), and a query-carrying address is not
  recorded: folding it onto the bare address would have let a
  hostile announcement poison a healthy shelf's backoff, since
  sync appends `/catalog` after the query and the fetch cannot
  reach the shelf. Holder statements were re-reviewed in the
  same pass (forged/inflated claims, Sybil counts, expiry, caps,
  hostile shapes): claims still never raise known copies and no
  new flaw was found; the known limit stands that the
  256-statement cap is first-come, so Sybil claims can crowd out
  honest ones until they expire — any eviction rule based on
  what a statement claims is one a Sybil can mimic, since work
  IDs are public.
- **Sync and serving abuse.** `/catalog` and `/chunk/` are public by
  design (a shelf anyone may copy). Serving rate limits added
  2026-12-12: per-client and global token buckets (catalog small,
  chunks generous), a handler-thread cap, `429`/`503` with
  `Retry-After`, and a sync client that waits out pacing with
  bounded retries — reproduced first (300 catalog requests in a
  burst, all served). Remaining: limits bound rate, not a day's
  total; a flood can spend the global budget and starve honest
  peers; loopback is exempt by default (a same-machine reverse
  proxy needs `--rate-limit-loopback`); an observer can still see
  what a node holds and fetches over direct plain HTTP. Local peer
  reputation added 2026-12-12: per-address catalog/chunk outcomes
  this shelf observed order `sync-known` and chunk fetching, with
  bounded backoff for repeatedly failing addresses — announcement-
  order dialing previously paid a full timeout for every dead
  address every round. Deliberately never gossiped (a shared
  score is a Sybil/defamation machine) and never a substitute for
  verification; a peer that behaves and then corrupts is caught
  by the same hashes, asked first once. A catalog failure through
  a proxy is not blamed on the peer. SOCKS5
  proxy sync added 2026-12-12 (hostnames resolved by the proxy,
  `.onion` reachable, redirects and environment proxies cannot
  step outside it, failure closed with no direct fallback —
  locked in tests against a fake proxy); extended 2026-12-12 to
  `fetch-list`/`check-address` (checked redirects and the
  private-address refusal hold inside the proxy, `.onion` shelves
  checkable, environment proxies cannot reroute even direct
  downloads/probes). Handshake/address hardening 2026-12-13,
  reproduced first: the per-recv timeout let a dripping proxy
  hold a sync for 4.4s against a 0.6s timeout, a scoped IPv6
  destination was packed without its zone (the proxy would
  connect on its own link), alternate IPv4 spellings travelled
  as names, NUL/space/slash hostnames travelled verbatim, and a
  directly built proxy config skipped every parser check. One
  handshake deadline, destinations judged by the public-address
  helper, both hosts validated however constructed. Remaining: plain HTTP through a proxy is
  readable at its exit unless `.onion`/HTTPS, and only
  no-authentication proxies are supported.
- **Catalog growth.** Records are never pruned or superseded in
  storage; a long-lived node accumulates every record it has seen.
- **Silent local corruption (bad-days slice, 2026-12-12).**
  Reproduced: flip one byte in a held chunk and `stats` still
  exits 0 (`works_held: 0`, `chunks: 0`, no warning), `list` looks
  normal, and only `get` fails — calling the corrupt chunk
  "missing", because load silently drops chunks that no longer
  hash to their name. Nothing let an operator check a whole shelf
  without reading every work. Fix: `doctor`, a strictly read-only
  audit of the data directory (never loading a Node, which would
  create/rewrite state and drop the corruption under audit):
  held works reassembled and hash-verified with missing / corrupt /
  wrong-size chunks and non-assembling manifests distinguished,
  catalog signatures checked, pending partials and orphan chunks
  counted, unreadable state files reported by name including the
  fail-closed ones, key files checked, storage vs budget, expired
  announcements counted; problems exit 1, warnings alone exit 0,
  `--json` for scheduled checks. Found on the way, in published
  code: a malformed entry in `records.json` / `collections.json` /
  `peers.json` (missing required fields) crashed node startup with
  a `TypeError` traceback, because `from_dict` raises and `_load`
  did not catch it — the sync ingest path already guarded this,
  local load did not. `_load` now skips malformed entries like
  unverifiable ones, and doctor reports them. Remaining at the
  time: audit only, no automatic repair (closed by `repair`,
  below); mass-node-loss and key-compromise drills were still
  missing then (closed by `drill`, below).
- **No backup existed to restore (bad-days slice, 2026-12-12).**
  Doctor's advice and the operator guide both said "restore a
  backup", but the only file export was the catalog bundle — no
  work bytes, no keys — so a dead disk meant the shelf was gone
  however healthy doctor had last found it. Fix: `backup` /
  `restore`, working directly on the data directory like doctor.
  Backup is read-only, refuses to overwrite an archive or write
  one inside the shelf, archives an allowlist (state files +
  `chunks/<64-hex>`; keys only with `--include-keys`, derived
  index never), reports unknown files and symlinks as skipped,
  and re-hashes while streaming so a shelf changing mid-backup
  aborts instead of blending two moments. Restore is hostile-
  input ingest: entry/size/manifest caps before extraction,
  manifest and archive must agree exactly, path allowlist with
  key files admitted only when the manifest admits them (a key
  smuggled under `includes_keys: false` is refused), traversal,
  symlink, and encrypted entries refused, verify-while-streaming
  into staging with the target untouched on any failure, fresh-
  or-empty target only, restored keys 0600, and `doctor` audits
  the result with its exit code. Remaining: the archive is not
  encrypted (with keys it is a key), and the manifest is unsigned
  so a file-and-manifest rewrite is undetectable. (The
  mass-node-loss and key-compromise drills were still missing
  then; closed by `drill`, below.)
- **Doctor reported damage nothing could safely fix (bad-days
  slice, 2026-12-12).** After `doctor` and `backup`/`restore`, a
  shelf with corrupt or orphan chunks or malformed state entries
  still had no supported fix short of restoring a backup: a
  corrupt chunk file sat in the way of re-fetch bookkeeping, and
  hand-editing state JSON is how operator choices get silently
  dropped. Fix: `repair`, directly on the data directory like
  doctor, dry run by default (tree-hash tested to change
  nothing) and mutating only with `--apply`. It deletes only
  provably unusable data — orphan chunks (refused while any
  manifest is unreadable, since orphanhood is then unprovable)
  and referenced chunks whose bytes do not hash to their name
  (manifest, pin, and record stay; a later sync re-fetches,
  proven end to end) — and rewrites the catalog/peer/holder/
  pinned state files dropping only malformed, forged, or
  expired entries, valid entries kept exactly as parsed. An
  intact chunk of a size a manifest does not imply is kept and
  the manifest blamed: deleting intact data is not provably
  safe. Key files, fail-closed operator-choice files,
  manifests, unknown files, and symlinks are reported, never
  touched or followed; unparseable state files are left exactly
  as they are with the remedy named; exit code 1 while
  unrepairable problems remain. Remaining: repair cannot
  recover lost bytes (sync or backup does that).
- **Bad-days behaviour was mechanisms and unit tests, never a
  rehearsal (bad-days slice, 2026-12-12).** Replication, health,
  and signed revocation each had tests, but nothing ran the whole
  story — origin and most shelves gone, a reader surviving on one
  shelf; a leaked key's junk pinning, then revocation propagating
  and purging it — and reported step by step whether the composed
  behaviour matched the docs. Fix: `drill [--json]
  [mass-node-loss|key-compromise]`, dispatched before Node
  construction like doctor so the operator's shelf is never
  opened, read, or created. Both scenarios build temporary
  shelves with synthetic works and in-process sync only, record
  structured step results, clean up even on failure, and exit 0
  only when every step passes. The assertions include the honest
  negatives: health flags survivor/reader works at-risk rather
  than safe; a work whose every holder is gone stays unavailable
  (`get` raises, health orphan, syncing from shelves that lack it
  conjures nothing); revocation purges everything the dead key
  signed including its legitimate records, leaves other
  curators' records and already-pinned bytes exactly as
  documented, and signing with the dead key is refused.
  Remaining: a drill is an in-process simulation on one machine —
  it proves the mechanisms compose, not that a living network of
  independent shelves exists; health counts sources seen
  serving, so a lost shelf keeps counting until its sighting
  expires; drill identities come from public fixed seeds and
  must never sign anything real.
- **The full-text index could speak for books it never read
  (index-authentication slice, 2026-12-13).** Cached segments were
  trusted once the held bytes re-verified — but that proves the
  book, not that the segments came from it. Reproduced: a planted
  `fulltext_index.json` naming a held work made search return it
  for invented words with a fabricated snippet, and empty planted
  segments hid its real text. The load scan also sliced to the
  work cap before validation, so junk entries crowded real ones
  out. Fix: each persisted entry carries an HMAC over work ID,
  format, and segments under a random local key
  (`fulltext_index.key`, owner-only, published by hard link,
  never backed up or bundled with the index; a symlinked or
  damaged key authenticates nothing); unauthenticated entries are
  dropped and re-extracted, and the load scan runs bounded past
  junk. Remaining: whoever can read the whole shelf directory can
  read the key and forge entries, as they can replace any state
  file — the MAC stops an index arriving without this shelf's key
  from attributing words to its books.
- **Every catalog search re-tokenized the whole catalog
  (catalog-search hardening, 2026-12-13).** Search prepared nothing
  between queries: each call re-folded and re-tokenized every
  title, author, and tag, and a tag/author filter rebuilt its
  wanted set and re-tokenized itself once per record examined.
  Reproduced inside the catalog caps: 300 records with
  near-maximum accented fields cost ~0.6s per search and an
  ordinary 20,000-record catalog ~0.7s, identical on every repeat
  in the reader. Fix: prepared record parts (distinct folded words
  per weighted field, folded tag set) are cached in memory,
  bounded at 131,072 records and 32M characters with LRU eviction
  and keyed by the exact field values, so a corrected record is
  never searched as its earlier self; matching is substring search
  over joined distinct words (a token has no space, so it matches
  inside a word exactly as the word scan did — pinned by a
  differential test); filters fold their own values once; accent
  folding deletes combining marks via a translation table instead
  of a per-character Python loop. Repeat searches over the same
  catalogs now cost milliseconds to ~0.1s. Remaining: the first
  search over a catalog still pays to prepare it, and a catalog
  whose prepared form exceeds the character bound re-prepares its
  evicted tail each time — bounded and proportional, not free.
- **One oversized TXT outran the full-text scan budget (scan
  hardening, 2026-12-13).** The 20M-character budget was checked
  only between works, so a single TXT inside the 64 MiB per-work
  cap was searched entire — and past the index cap it is never
  cached, so every search paid again. Reproduced: 32 MiB of small
  repeated words cost ~23 seconds per search, folding every word
  in Python. Fix: the budget truncates inside a work and the
  report says the scan stopped early; matching walks bounded
  whitespace-cut chunks, skips ASCII chunks containing no query
  token by substring scan, and counts distinct words per chunk
  with a bounded fold cache. The same work now searches in well
  under a second. Remaining: a work past the budget is searched
  only up to it (reported, never silent), and text of many
  distinct accented words still costs seconds inside the budget —
  bounded and proportional, not free.
- **The remaining operator state files failed open or unbounded
  (operator-state slice, 2026-12-13).** Reviewing the load paths of
  `peers.json`, `trust.json`, `policy.json`, `pledges.json`,
  `declined.json`, and `key_statements.json` reproduced: an
  unhashable trust entry crashing startup with `TypeError` instead
  of the named fail-closed refusal; `declined.json` silently
  dropping malformed entries (an unpin decision could vanish and
  sync would re-pin the work) and loading an unbounded list;
  `peers.json` scanned and signature-verified without bound, and a
  peer name carrying escape sequences or bidi controls verifying
  and printing raw in the `peers` listing; a future-dated key
  statement — which ingest refuses to learn because it would win
  every newest-wins comparison for years — loading from disk, so
  no later honest rotation could supersede it; a policy entry
  carrying escape sequences reaching the terminal in
  `policy show`; trust and policy caps checked only after scanning
  millions of duplicate entries; and a pledge dated years in the
  future binding the shelf immediately. Fix: each is now a named
  fail-closed refusal or a bounded scan, peer names with terminal
  controls never verify, and doctor/repair report the same
  conditions the loader refuses. Remaining: entries past the peer
  scan bound are not read, a shelf whose clock is set back more
  than a day after learning a statement will refuse to start
  until the clock or the file is fixed, and whoever can write the
  shelf directory can still replace a state file outright.
- **Backup/restore predated the checklist (backup-hardening slice,
  2026-12-13).** Applying the shelf-state checklist to
  `backup.py` reproduced: a manifest `created_at` far in the
  future restored every file and then crashed the CLI printing
  the date, so the post-restore `doctor` never ran; `reading.json`
  — owner-only on the shelf — came back group/world-readable and
  the chunks directory landed world-writable under umask 0; a
  state file, or the whole `chunks` directory, swapped for a
  symlink between inventory and read was followed, archiving
  outside content under a shelf name (a FIFO swap would have hung
  the backup); the total-size cap was checked only after hashing
  the whole shelf; the inventory materialised the whole directory
  and reported skipped files without bound; a target directory
  that appeared during extraction was silently replaced by the
  rename; the entry-count cap was checked only after `zipfile`
  parsed a few hundred thousand central-directory entries into
  memory (a 65 MB archive peaked near 380 MB); and a destination
  name near the filesystem limit failed on its temporary name.
  Fix: future stamps refused before extraction (one day of skew,
  and backup refuses to write one), private files exact 0600 from
  the first byte and chunks 0755, shelf reads pinned to directory
  descriptors with `O_NOFOLLOW` and file-identity checks,
  streaming inventory with a bounded skipped report, size cap
  from file sizes before hashing, entry count read from the zip
  end-of-central-directory (zip64 included) before parsing, the
  target re-checked just before the rename, the archive itself
  required to be a regular file opened non-blocking, and
  truncated temporary-name prefixes. Remaining: a writer racing
  the final rename itself can still win that last instant, modes
  other than the private files are not preserved, and whoever can
  write the shelf directory can replace its files outright.
- **Catalog text carried terminal controls (catalog-text slice,
  2026-12-13).** Peer names and policy entries had been hardened,
  but the catalog itself had not: a signed record whose title held
  an escape sequence and a bidirectional override verified,
  synced, and printed raw in `search`/`list` — a hostile curator
  could clear the operator's screen, forge output lines, drive
  OSC sequences, and make a title read as something it is not;
  collection names/descriptions had the same hole, and `add_work`
  stored such a record locally without validating it (other
  shelves would have refused it). Fix: structural validation
  refuses C0/C1 controls and bidi override/isolate characters in
  every catalog/collection text field (newlines/tabs only in
  license, provenance, and descriptions; Unicode spaces and the
  zero-width joiner/non-joiner stay allowed), titles/names/tags
  must contain a visible character, `add_work` validates before
  touching the shelf, bulk/fetch-list imports skip a refused item
  instead of crashing, and the CLI sanitizes record text it
  prints as defense in depth. Remaining: homoglyph look-alikes
  and other purely visual spoofing are not detectable this way —
  the curator key, not the title's appearance, is the identity.
- **Alternate address spellings bypassed the LAN refusal
  (address-encoding slice, 2026-12-13).** The private-address
  judgement recognised only dotted-quad IPv4, so a fetch list (or a
  hostile peer announcement fed to `sync-known`, or a redirect)
  naming `127.1`, the single integer `2130706433`, hex
  `0x7f000001`, or octal `0177.0.0.1` was classified as a public
  DNS name and dialed — reproduced downloading from a loopback
  server without `--allow-private`. Percent-encoded hostnames
  (`%31%32%37.0.0.1`, decoded by the HTTP stack) and trailing-dot
  `localhost.` / `shelf.local.` slipped the same check, fullwidth
  digits and ideographic dots IDNA-map onto `127.0.0.1`, and a
  fetch-list `sha256` that was falsy but not a string (`[]`, `0`,
  `null`) crashed the CLI instead of skipping the entry. Fix: one
  shared judgement parses every inet_aton spelling (1–4 parts,
  decimal/hex/octal, last part filling the remaining bytes),
  IDNA-maps Unicode hosts before judging, refuses percent-encoded
  hostnames, strips trailing dots for local names, and fails
  closed on numeric-looking hosts that name no valid address;
  reachability names the real kind (`2130706433` is loopback);
  raw Unicode hostnames are refused with punycode advice in peer
  addresses and fetch-list URLs; a non-string `sha256` skips its
  entry. Remaining: a public DNS name that resolves inside the
  operator's network is still not detected (validation does not
  resolve), and an explicitly typed `sync <url>` / `check-address`
  still dials exactly what the operator named.

- **Reader Host guard was a prefix test.** Reproduced over HTTP:
  the loopback reader answered 200 to `Host: 127.evil.example` and
  `Host: 127.0.0.1.evil.example`, public names an attacker can
  register and rebind to 127.0.0.1 — the DNS-rebinding attack the
  guard exists to stop, reading the whole shelf through the
  operator's browser. `[::1]evil`, a non-numeric port, and a
  `127.evil.example` bind also passed as "loopback". The whole host
  is now judged with the shared address parser: `localhost`
  (trailing dot, special-use subdomains) or a literal loopback
  address in any resolver spelling; bind and header share the test.
  Remaining: binding beyond loopback publishes the shelf
  unauthenticated, by the operator's explicit choice.

- **HTTP connection cap was checked after parsing; TLS handshake
  ran in the accept loop.** Reproduced: forty partial requests
  against a shelf cap of four pinned forty threads indefinitely
  (the slot was taken inside `do_GET`, after headers, and shelf/
  reader handlers had no socket timeout — a client that stopped
  reading a large catalog pinned its slot the same way, and every
  disconnect printed a traceback). Worse, wrapping the listening
  socket for TLS made `accept()` perform each handshake, so one
  raw connection that never spoke TLS blocked every later HTTPS
  peer to a shelf or relay. Fix: one bounded server
  (`httpserver.py`) for shelf, reader, and relay — connection slot
  taken before a thread exists, excess plain-HTTP connections get
  `503` + `Retry-After` and excess HTTPS connections are closed,
  handshake deferred to the handler thread, 60-second socket
  inactivity bound on all three handlers, connection errors end
  quietly, non-GET shelf methods answer `405` inside the rate
  limit instead of the stock unmetered `501`. Remaining: a flood
  can fill every slot for one inactivity window, and a client
  trickling a byte just inside each window holds its slot longer,
  bounded by the existing header/body caps.

- **Release verify caps counted only what was accepted.** Reproduced:
  300,000 directory members produced 300,001 problems (the member cap
  counted accepted members only and the problem list was uncapped), a
  2 GiB member of zeros was decompressed in full while being skipped
  for exceeding the size cap, duplicate members at the size cap were
  decompressed without counting toward the total, and `/dev/zero` as
  the archive or the checksum file hung verify forever (stat size 0
  passed the cap, then the read never ended). A legit archive at the
  member cap also failed, because the manifest pushed the accepted
  count past it. Fix: every member header counts toward the cap
  (entries plus manifest), the decompressed stream has its own
  budget, the problem list is capped with terminal conditions always
  reported, archive and checksum must be regular files read under a
  cap, the reported version must match the version charset (a prefix
  carrying terminal escapes is a problem, never printed raw), and the
  build refuses what verify would reject (count/size/total/archive
  caps judged before content is loaded, exclusive-create writes).
  Remaining: verify still holds the archive and its accepted members
  in memory, bounded by the caps; the checksum remains unsigned
  until the operator signing step.

- **A relayed shelf id could be stolen after the idle prune.**
  Reproduced: the shelf id was random and the relay remembered its
  secret only while the shelf stayed registered, so after 180 idle
  seconds (or a relay restart, which forgets every shelf) anyone
  holding the shared registration token could re-register a known
  shelf id with their own secret and take over the address peers
  already knew — the docs claimed the opposite. Fix: the shelf id
  is now derived from the secret (first 128 bits of a
  domain-separated SHA-256) and registration refuses an id that
  does not derive from the secret presented, so claiming an
  announced address needs a preimage, with no tombstone state for
  the relay to keep. A pre-derivation identity keeps its secret
  and moves once to the derived id on first load (persisted
  atomically, other relays untouched); the printed address changes
  and must be re-announced. Remaining: the registration token is
  still shared among carried shelves, so a token holder can
  register their own shelves up to the cap; the relay still sees
  and can withhold what it carries.

- **Self-signed reuse judged SAN coverage by substring.** Reproduced:
  a certificate covering `example.com.evil.org` and `192.0.2.40` was
  accepted on reuse as covering `example.com` and `192.0.2.4`, so
  serve claimed coverage every pinning peer would then fail
  verification against; conversely an equivalent IPv6 spelling
  (`2001:0db8:...:0001` for a certificate holding `2001:db8::1`) was
  refused, because the tool prints the expanded uppercase form. A
  key loosened to `0666` (folder `0777`) also stayed that way on
  reuse, the fingerprint read its file unbounded (a FIFO would hang
  serve), a FIFO at the key path was misreported as half a pair, and
  an openssl timeout escaped as a traceback. Fix: printed SAN
  entries are parsed whole and compared exactly after normalization
  (DNS lowercased, trailing dot stripped; IPs as addresses), reuse
  re-tightens key (`0600`, fail-closed) and folder (`0700`) on
  POSIX, non-regular files at either path are refused by name, the
  fingerprint reads only a regular file of at most 1 MiB (opened
  non-blocking where the platform allows, judged by fstat), and
  every openssl call converts timeout/OS errors to the named
  refusal. Remaining: the coverage check trusts the certificate
  tool's own printing of the certificate it loaded, and whoever can
  write the shelf's data directory can replace the pair — peers
  detect that as a pin failure and must re-pin; it is not
  prevented.

- **CLI output writes followed a planted symlink.** Reproduced:
  `get --out` and `export-catalog` (and `trust export`,
  `export-directory`) wrote with `Path.write_bytes`, so a symlink
  planted at the output name was followed and its target
  destroyed — a `bundle.json` link to the curator key would erase
  the key — a FIFO at the output name hung the command forever,
  and a directory raised a traceback. The capped input reads
  (`import-catalog`, `import-directory`, `fetch-list`,
  `trust import`, `commons verify`/`adopt`) opened the named path
  plainly, so a FIFO there hung them too, and `add` read whatever
  it was pointed at without bound, a device such as /dev/zero
  without end. Fix: one pair of CLI helpers — writes open with
  `O_NOFOLLOW`/`O_NONBLOCK` and check the descriptor regular
  before truncating, inputs open non-blocking and must be regular
  files before anything is read, and every failure is a named
  refusal with exit 1. Overwriting a plain regular file stays
  allowed (re-exporting over last week's bundle is ordinary), and
  a symlink to a regular file is still followed on input, where
  the operator named that file. Remaining: a hard link at the
  output name is the same file as its target and cannot be told
  apart from the file the operator meant to overwrite, and
  whoever can write the output directory can still replace the
  finished file afterwards.

- **CCITT two-dimensional decoding was quadratic in the width.**
  Reproduced: `_decode_2d_row` rescanned the reference row's
  changing elements from the start for every mode code, so an
  alternating reference row cost 0.026s / 0.098s / 0.397s / 1.514s
  per row at widths 1,000 / 2,000 / 4,000 / 8,000 — quadrupling
  per doubling. At the reader's own caps (20,000 columns, 16M
  pixels, 8 MiB stream) a two-megabyte Group 4 stream of
  alternating rows obeyed every stated cap and still cost hours
  of CPU to serve one scanned image. Fix: the decoder walks the
  changing elements with an index that only advances (the last
  placed element never moves backwards, and the colour a changing
  element switches to alternates along the list, sentinel
  included, so the next element of the other colour is the first
  past it or the one after), making a row's cost proportional to
  its width and mode count; the mode-code table is also built
  once instead of per mode. A differential test checks 300 random
  valid two-dimensional rows against the full-scan reading of the
  mode semantics. Remaining: a maximum-size bilevel image is
  still 16M pixels decoded and re-encoded in Python, so serving
  one legitimately costs seconds — bounded and proportional to
  the stated size now, not free.

- **Batch ingest saved the whole shelf once per record.**
  Reproduced: syncing 300 small works onto a fresh shelf took
  28.8 s and 301 full saves — every accepted record rewrote every
  state file and rescanned every chunk, so a large catalog sync
  (the first sync a new volunteer runs) cost quadratic disk work
  and a hostile peer could make a shelf rewrite itself 100,000
  times with one catalog. Fix: `add_record`/`add_collection`/
  `add_work` take `save=False` like the peer/holder/key-statement
  paths already did, and every batch caller (sync ingest, peer and
  holder gossip in-process and over HTTP, peer-directory import,
  bulk folder import, fetch lists) saves once at the end; single
  adds still save immediately. The same 300-work sync now takes
  0.21 s with one save (`tests/test_batch_save.py`). Remaining:
  a crash mid-batch persists none of that batch — the sync is
  simply retried, which is the safer side to land on. One save
  rewriting every state file was the remaining cost, closed by
  the save-skip entry at the end of this review.

- **PDF object parsing copied the tail once per fake header.**
  Reproduced: `_parse_objects` searched for `endobj` from every
  header and copied everything up to it, so 1,000 fake headers
  before a 2 MiB tail retained gigabytes and the reader process
  was killed for memory; an object number (or `/Length`, or an
  object stream's `/N`/`/First`) stated with 5,000 digits raised
  `ValueError` instead of being refused. Fix: one forward scan
  shared by every header for both `endobj` and the `stream`
  keyword, a 1 MiB per-object body cap, a raw-stream cap at twice
  the decoded cap (an over-cap stream reads empty, never as a
  truncated prefix that could pass as the whole page), a 128 MiB
  total retained budget, and numbers past ten digits refused
  (`tests/test_pdf_object_parsing_hardening.py`). The same hostile
  file now parses in hundredths of a second retaining nothing.
  Remaining: a legitimate dictionary past 1 MiB, or objects past
  the retained budget in a very large book, are skipped and their
  pages noted rather than read — the verified download is the
  complete book.

- **EPUB stylesheet lookup rescanned every rule per element.**
  Reproduced: `_sheet_value` scanned all rules (up to the
  2,000-rule cap) for every element and every property the
  reader asks about, so a book inside every stated cap — 2,000
  class rules and a chapter of small paragraphs — cost minutes
  of CPU to open (100 rules x 500 paragraphs already ~0.6 s).
  Fix: rules are indexed once per chapter — same property and
  selector collapsed to their cascade winner, the rest bucketed
  by property, id, and rarest class, plain element rules
  precomputed per tag, lookups memoised on the part of the
  element's signature a rule for that property can see (junk
  classes cannot defeat the memo); a differential test pins the
  indexed answer to the plain scan's, exact ties included
  (`tests/test_epub_css_index_hardening.py`). The hostile shape
  (2,000 rules, 5,000 paragraphs) now opens in ~1.4 s.
  Remaining: adversarial selector combinations (many
  multi-class rules sharing frequent classes, each element a
  distinct relevant class set) still scan their candidate
  bucket per element, bounded by the 2,000-rule cap.

- **Per-work reports rescanned the whole catalog per work
  (records-index hardening, 2026-12-14).** `records_for` is a full
  catalog scan, and `replication_health` asked it for every work:
  reproduced at 8,000 records costing ~4.3 s for one `health`
  report, quadratic toward the 100,000-record per-sync cap, where
  it would take minutes. Full-text search (per held work), edition
  linking (per linked record), and packaging a starter commons
  (per listed work, up to 10,000) had the same shape. Fix:
  `records_by_work` groups the catalog in one pass and those
  callers group once; a differential test pins the grouped
  answers to the naive scans and a timing regression guards the
  health report (`tests/test_records_index_hardening.py`). The
  8,000-record report now costs ~0.07 s. Remaining: a single-work
  lookup (`records_for`, reader work pages) still scans the
  catalog once per page — linear per page, not per work listed.

- **Single-work lookups scanned the catalog per reader page
  (records-for index hardening, 2026-12-14).** The remaining item
  above: `records_for` is asked several times per reader work page
  and `editions_of` grouped the whole catalog, so 200 lookups
  over 50,000 records cost ~1.8 s — a large shelf's reader slowed
  with every record replicated, though the page shows one work.
  Fix: the catalog dict maintains work/edition indexes on every
  mutation route (assignment, deletion, `pop`, `clear`, `update`,
  `setdefault`, `|=`) — bundle import and the starter shelf write
  `node.records` directly — keeping first-insertion order so
  answers match the naive scans exactly, duplicates included; a
  plain dict swapped in wholesale is scanned, never trusted
  stale. Differential tests pin both lookups to the naive scans
  under randomized mutations, with a timing regression
  (`tests/test_records_for_index_hardening.py`). Same 200 lookups
  now cost ~0.001 s. Remaining: mutating a stored record's
  `work_id`/`edition_of` in place is not tracked (nothing in the
  codebase does that — records are replaced, not edited), and
  whole-catalog operations (search, health) remain linear in
  catalog size by design.

- **Pledge status was quadratic in a collection's works
  (pledge-status hardening, 2026-12-14).** `pledge_status` asked
  `current_collections()` once per pledge — rescanning and
  re-deriving forks over every collection each time — tested
  membership in the held *list* for every work, and re-asked
  `has_work` per work for the copy count. Reproduced: one pledge
  to a collection at the 10,000-work cap, all held, cost ~1.6 s;
  500 pledges over 2,000 collections cost ~1.3 s. Fix: follow
  targets resolve from one current-collections pass, held checks
  are cached per work for the report, and counts come from the
  flags, duplicates counted as before. Timing regressions guard
  both shapes (`tests/test_pledge_status_hardening.py`).
  Remaining: a report listing many large collections still costs
  linear time in the works it lists, by design.

- **Collection-target resolution re-hashed every collection
  (collection-works hardening, 2026-12-14).**
  `_collection_works_for` -- shared by the pinning policy and
  preservation pledges, so paid on every sync, health report,
  and unpin that resolved one -- asked every held collection for
  its `collection_id`, a canonical-JSON hash of the whole signed
  payload, work list included, even when the only target was a
  follow ID. Reproduced: 200 collections at the 10,000-work cap
  cost ~6.6 s to resolve one follow target. Fix: exact version
  IDs resolve by direct lookup (every write path keys the
  collections dict by the computed ID; the matched collection is
  re-hashed once to confirm, so a value planted under another
  collection's ID selects nothing), and only follow-ID targets
  derive current versions. Differential tests pin resolution to
  the naive scan, with a timing regression
  (`tests/test_collection_works_hardening.py`). Remaining: a
  collection hand-planted in memory under a wrong key is not
  found by exact ID -- it cannot persist that way, since
  `collections.json` is a list and load re-keys by ID.

- **Collection listings re-hashed every collection shown
  (collection-listing hardening, 2026-12-14).** The reader
  collections/curator pages, the collection page's history links,
  and `collection list` asked every shown collection for its
  `collection_id` -- a canonical-JSON hash of the whole signed
  payload, work list included -- and `collection_history` /
  `collection_forks` sorted by it. Reproduced: 100 collections
  at the 10,000-work cap cost ~0.7 s per collections or curator
  page, and a 100-version history of such collections ~0.7 s to
  sort, paid again identically on every reload. Fix: `*_items`
  variants on the node carry each collection's ID from the dict
  key it is held under (every write path keys the dict by the
  computed ID), and the reader/CLI listings use them; the plain
  variants keep their answers. Differential tests pin the items
  to naive ID derivation, with timing regressions
  (`tests/test_collection_listing_hardening.py`). Remaining: a
  collection hand-planted in memory under a wrong key is listed
  under that key -- which is also the key its page resolves by;
  it cannot persist that way, since `collections.json` is a list
  and load re-keys by ID.

- **Curator page scanned the whole catalog
  (curator-index hardening, 2026-12-14).** The reader curator
  page filtered every record in the catalog to list one
  curator's works, so its cost was linear in catalog size even
  for a curator with a single record. Reproduced: 100 pages over
  50,000 records with one match cost ~2.7 s, paid again
  identically on every reload. Fix: the catalog dict's
  work/edition indexes now carry a by-curator index, maintained
  on every mutation route (assignment/replacement, deletion,
  `pop`, `popitem`, `clear`, `update`, `setdefault`, `|=`) and
  keeping first-insertion order so answers match the naive scan
  exactly; `Node.records_for_curator` serves the page, and a
  plain dict swapped in wholesale is scanned, never trusted
  stale. Differential tests pin the index to the naive scan
  under randomized mutations, with a timing regression
  (`tests/test_curator_index_hardening.py`). The same 100 pages
  now cost ~0.002 s. Remaining: mutating a stored record's
  `curator` in place is not tracked (nothing in the codebase
  does that -- records are replaced, not edited), and
  whole-catalog operations (search, health) remain linear in
  catalog size by design.

- **Sync ingest rescanned every chunk on the shelf per work
  (ingest chunk-index hardening, 2026-12-14).** Each incomplete
  work a peer offered rebuilt the set of every chunk ID every held
  and pending manifest references (the pending-cap check), copied
  every stored chunk ID into a set (the held-chunk count), and
  each completed work copied the whole chunk dict to assemble;
  pruning a poisoned pending manifest rebuilt the referenced set
  again. Reproduced on a shelf of 5,000 works / 100,000 chunks:
  ~8 ms per pending-cap check and ~4 ms per held-chunk count, so
  a peer offering a thousand incomplete works made one sync pay
  seconds of rescanning for works that each changed a handful of
  chunks, worse on a bigger shelf. Fix: ingest builds chunk
  reference counts once (`_ChunkReferences`) and follows each
  manifest/chunk change it makes, so the pending cap, pruning,
  and the held count each cost the work's own chunks; assembly
  reads staged-over-stored through a chained map instead of a
  copied dict. Differential tests pin the index to the naive
  scans under randomized changes, with a timing regression
  (`tests/test_ingest_chunk_index_hardening.py`). Remaining: the
  index is built per sync (linear in shelf size once);
  single-operation callers are covered by the prune-index entry
  below.

- **Freeing one work rescanned every chunk on the shelf
  (prune-index hardening, 2026-12-14).** The ingest entry above
  left single-operation callers scanning: `_prune_unreferenced`,
  asked by `unpin` and by a curator purge, rebuilt the set of
  every chunk ID every held and pending manifest references, so
  freeing one work cost linear time in shelf size. Reproduced:
  ~9 ms per prune on a 5,000-work / 100,000-chunk shelf, ~54 ms
  at 20,000 works / 400,000 chunks (20 unpins there ~1.1 s), so
  an operator cleaning up after a spammer paid the whole shelf
  again for every work freed. Fix: the held and pending manifest
  dicts maintain chunk reference counts on every mutation route
  (assignment/replacement, deletion, `pop`, `popitem`, `clear`,
  `update`, `setdefault`, `|=`; bundle import writes
  `node.pending` directly), a chunk ID repeated inside one
  manifest counting once as the set-based scan counted it, and
  pruning answers from the counts in the candidate chunks' own
  time; a plain dict swapped in wholesale for either is scanned,
  never trusted stale. Differential tests pin the counts to the
  naive scan under randomized mutations, with shared-chunk
  survival through `unpin` and purge and a timing regression
  (`tests/test_prune_index_hardening.py`). The same 20 unpins now
  cost ~1 ms. Remaining: mutating a stored manifest's
  `chunk_ids` in place is not tracked (nothing in the codebase
  does that -- manifests are replaced, not edited), the ingest
  index is still built per sync, and whole-catalog operations
  (search, health) remain linear in catalog size by design;
  finding a curator's material to purge is covered by the
  purge-index entry below.

- **Purging one curator rescanned the whole catalog, per key
  (purge-index hardening, 2026-12-14).** `_purge_curator_material`
  -- asked by every block, revocation, and rotation -- scanned
  every record and collection, rebuilt the vouched-work set from
  every record, and scanned every pending partial. A sync may
  carry 10,000 key statements and a shared blocklist 10,000 keys,
  so one sync was quadratic in catalog size even for keys that
  had signed nothing here. Reproduced: 200 unknown-curator blocks
  over 50,000 records took ~5.2 s. It also dropped *every*
  unvouched pending partial on any purge, so an unrelated
  revocation deleted other works' resumable state. Fix: the
  purge answers from the maintained curator indexes (collections
  gained one, like records, on every mutation route; bundle
  import writes `node.collections` directly), the statement-cap
  known-curator check and the fresh-key budget's known set read
  the same indexes, and only pending works the purge itself may
  have unvouched are candidates -- a work another record still
  vouches for, or a pinned work, keeps its partial. Plain dicts
  swapped in wholesale are scanned, never trusted stale.
  Differential tests pin the collection index to the naive scan
  under randomized mutations, with purge semantics and a timing
  regression (`tests/test_purge_index_hardening.py`). Remaining:
  mutating a stored record's or collection's `curator` in place
  is not tracked (nothing does that -- they are replaced, not
  edited), and whole-catalog operations (search, health) remain
  linear in catalog size by design.

- **Already-held signed material was re-verified on every sync
  (duplicate-verify hardening, 2026-12-14).** Every sync re-offers
  the peer's whole catalog, and ingest verified each record twice
  -- once in the sync loop and again inside `add_record` --
  including records the shelf already held; collections, key
  statements, peer announcements, and holder statements were
  likewise re-verified on replay, and bundle re-import verified
  every duplicate. Reproduced: re-syncing 50 already-held records
  cost 100 signature verifications (~4.3 s under the pure-Python
  fallback at ~28 ms per verification), so re-syncing a
  100,000-record catalog was hours of CPU for zero new material,
  payable again on every round a hostile peer chose to offer it.
  Fix: an exact duplicate -- every field, signature included --
  of material already held is recognised without verification
  (the held copy was verified when first accepted), stale replays
  of statements/announcements are refused before verification
  since they are refused either way, and sync ingest passes its
  own verification to `add_record`/`add_collection` so new
  material is verified exactly once. A same-ID record with a
  different signature is not a duplicate: it is verified and
  rejected, and the held record is untouched. Tests count
  verifications (`tests/test_duplicate_verify_hardening.py`).
  Remaining: forged *new* material still costs one verification
  each, bounded by the per-sync ingest caps; loading a shelf from
  disk still verifies its catalog, since the disk copy is not
  trusted the way an in-memory accepted copy is.

- **A small commons package could spend a hundred thousand
  signature verifications (commons verify-budget hardening,
  2026-12-15).** `verify_commons` capped the embedded bundle
  sections by the generic bundle caps (100,000 records, 10,000
  collections, 100,000 manifests) and verified every entry's
  signature before the checks that say it cannot belong to the
  one collection the package describes; unvouched manifests also
  paid structural validation and a Merkle recomputation before
  the voucher check. Reproduced: a package listing one work,
  carrying 2,000 forged records for unlisted works and 2,000
  forged collections from an unrelated series, cost 4,002
  signature verifications before refusal (under the pure-Python
  fallback, minutes of CPU for a file that describes one book).
  Fix: the embedded sections are capped by what the package
  describes -- one record and one manifest per listed work, one
  collection per version up to the header's, each plus one so
  the first extra entry is named for what it is (a fork, a
  duplicate, an unlisted work) instead of only counted -- and
  entries that cannot belong (unlisted or already-described
  work, another curator or series, a repeated or
  newer-than-header version, an unvouched manifest) are refused
  before any signature verification or Merkle recomputation.
  The same package now costs 2 verifications, its own material.
  Tests count verifications
  (`tests/test_commons_verify_budget.py`). Remaining: forged
  material that *could* belong -- a record for a listed work, a
  collection in the named series at an unclaimed version --
  still costs one verification each, bounded by the described
  size of the package; that verification is the point of verify.

- **Dead material still cost a signature verification each on the
  remaining intake paths (intake verify-budget hardening,
  2026-12-15).** The bundle-import and commons rounds made cheap
  refusals precede verification there, but directory import
  verified every entry before freshness, duplicate, already-held,
  and cap checks; bundle peer/holder sections verified
  same-timestamp entries that could not replace the held one;
  announcement, holder-statement, and key-statement intake
  verified before their storage-cap refusal; and sync ingest
  verified records/collections before the revoked-key check
  (bundle import already checked it first). Reproduced, counting
  verifications: a directory listing one good announcement padded
  with 200 expired forged, 200 future-dated forged, and 200 older
  forged copies of the good key cost 603 verifications to import
  and 602 to re-import; 100 same-timestamp forged bundle peers
  plus 100 holders cost 200; 100 fresh forged announcements,
  holder statements, or key statements at a full cap cost 100
  each; 101 records signed with a revoked key cost 101 on sync.
  Fix: structure, freshness, newest-per-key, not-newer-than-held,
  cap, and dead-key refusals are all made on the cheap facts
  first, per key verifying only the newest learnable entry and
  falling through to older ones only if it fails; `entries()` no
  longer verifies padding and adding its winners does not
  re-verify them. The padded directory now costs 2 verifications
  (publisher and winner), re-import 1; the other floods cost 0.
  A key statement about a known curator is never refused by the
  cap, so the revocation that matters is not delayed. Count
  reclassifications, documented in the report types: a forged
  entry in a cheap-refusal position counts expired, duplicate,
  already-known, or (bundle not-newer-than-held) rejected,
  without its signature being checked, instead of rejected after
  verifying. Tests count verifications
  (`tests/test_intake_verify_budget.py`). Remaining: forged
  material that could still be accepted -- a fresh announcement
  for a new key under the cap, the newest entry for its key, a
  record from a live curator -- still costs one verification
  each, bounded by the section and per-sync caps; that
  verification is the acceptance check itself. Loading a shelf
  from disk still verifies its catalog, as before.

- **Every save rewrote the whole shelf (save-skip hardening,
  2026-12-15).** Batch ingest saved once per batch, but that one
  save re-serialized and rewrote every state file and lstat-ed
  every chunk file, changed or not. Reproduced: on a shelf of
  20,000 records and 20,000 chunks, a save with nothing changed
  cost ~1.2 s and rewrote all eight state files identically (a
  15 MB `records.json`, inode changed), so a round that changed
  only reputation or holdings paid the whole shelf again, every
  round, worse as the shelf grows. Fix: `_save` remembers what
  it wrote -- the on-disk stamp (inode, size, mtime, ctime) of
  each state file, the mutation version of the catalog,
  collections, and manifest dicts (maintained on every mutation
  route, like their indexes), and the serialized text of the
  smaller sections -- and skips a file only while its stamp is
  exactly the one that write left, so a file deleted, edited,
  or swapped for a symlink since is rewritten over its own
  name exactly as before. The chunk directory is listed by
  name and type (no per-file stat) and the repair scan runs
  only when the listing disagrees with the chunk set, so a
  deleted chunk, a planted orphan, and a symlink over a
  chunk's name are still repaired; the directory's own
  timestamps were tried first and are too coarse -- an
  unlink-and-symlink inside one timestamp tick left them
  unchanged and the planted link survived, which the existing
  symlink test caught. The same unchanged save now costs
  ~0.02 s and rewrites nothing (`tests/test_save_skip_hardening.py`).
  Remaining: the first save after loading still wrote
  everything, closed by the first-save entry below; a chunk
  file's bytes edited in place are left as they were -- as
  the old scan also left a regular file -- with loading
  re-hashing it, and mutating a stored record, collection,
  or manifest in place is not tracked, as with the indexes;
  they are replaced, not edited.

- **The first save after loading rewrote the whole shelf
  (first-save skip hardening, 2026-12-15).** The save-skip
  memory started empty in every process, so a shelf loaded
  unchanged and saved once -- every CLI command that loads
  and then saves anything -- rewrote every state file
  identically. Reproduced: on a 5,000-record shelf the first
  save after loading cost ~1.1 s and rewrote all eight state
  files present (a 3.8 MB `records.json`, inode changed),
  where the second save rewrote none. Fix: `_load` seeds
  the save-skip memory for files it read cleanly and
  completely, stamp captured before reading so a file
  changed during or after the load is still rewritten. The
  versioned dicts (records, collections, manifests,
  pending) are seeded with their mutation version only
  when every entry was kept exactly once, in file order,
  round-tripping exactly -- the key set `_save` writes and
  the computed ID the file claims, which is the whole
  payload because `from_dict` copies those fields verbatim
  and validation pins their types -- so any entry dropped,
  deduplicated, capped, filtered by the blocklist or a key
  statement, or repaired (extra or missing fields, a wrong
  claimed ID) leaves the file unseeded and the first save
  persists the cleaning. The smaller sections are seeded
  with the digest of the bytes read (`statefile.py` now
  returns it beside the parsed value); `_save` already
  serializes those, and skips one only when the serialized
  bytes hash to that digest under an unchanged stamp, so
  any load-time transformation -- sanitizing holdings or
  reputation, pruning expired peers or holders, normalizing
  a policy, trust list, or pledge, superseding a key
  statement -- serializes differently and is rewritten,
  with no per-section audit to get wrong and no file text
  retained. Absent files `_save` would remove are seeded
  absent (a planted one is still removed); absent files it
  always writes are not seeded, so the first save creates
  them as before; a trust list or policy the caller supplied
  was never read and is never seeded. The same first save
  now costs ~0.01 s and rewrites nothing
  (`tests/test_first_save_skip.py`, including a shelf with
  all fourteen state files present, edited/deleted/
  symlink-swapped files after load, and each cleaning
  shape). Remaining: a versioned file that is entry-exact
  but hand-formatted keeps its formatting until that
  section next changes (the smaller sections, compared by
  digest, are canonicalized on the first save); loading
  still verifies the whole catalog, which is now the
  dominant cost of a load-and-save command; and the
  in-place-mutation and chunk-byte limits above are
  unchanged.

- **Curator page scanned every collection; collection listings
  rendered without bound (curator-collections hardening,
  2026-12-15).** The curator *records* index closed the records
  half of the curator page, but its collections half still
  derived the current version and every fork of every collection
  on the shelf to list one curator's, and a series history
  scanned them all too. Reproduced: 50 curator pages over
  50,000 collections with one match took ~22.3 s, paid again on
  every reload. The same pages also rendered without the cap
  every other listing has: 10,000 collections from one curator
  made a 5.6 MB curator page, 5,000 forked series a 3.8 MB
  collections page (one fork's leaders alone unbounded), and a
  series history linked every version ever signed. Fix: the
  collections dict's curator index now also keeps first-insertion
  sequence (catalog order under every mutation route, as the
  records index does), and `collection_items_for_curator` /
  `current_collection_items_for_curator` / history answer from
  it -- a series is scoped by its curator, so one curator's
  items derive exactly that curator's slice of the whole-shelf
  current/fork answer; a plain dict swapped in wholesale is
  scanned, never trusted stale. Reader listings cap at the
  usual 100 with an honest count: curator collections (first
  100 by name), forked series and leaders per fork, and history
  links (latest 100 versions). The same 50 pages now cost
  ~0.001 s, and the two hostile pages ~61 KB and ~82 KB
  (`tests/test_curator_collections_hardening.py`). Remaining:
  whole-shelf listings (collections page, `collection list`)
  remain linear in collections held by design, and mutating a
  stored collection's `curator` in place is not tracked, as
  with the other indexes. (The work page's own unbounded
  listings were capped the same day; see below.)

- **Work page rendered every record and edition of one work
  (work-page hardening, 2026-12-15).** Anyone can sign a catalog
  record for the same work and link editions to it, and the work
  page rendered each record's full metadata block plus every
  edition, without the cap every other listing has. Reproduced:
  5,000 records and 5,000 editions made a 5.9 MB page, paid again
  on every reload. Fix: both listings cap at the usual 100 with
  an honest shown-of-total count (editions counted as distinct
  edition works); the title and readable-format decision still
  consider every record (`tests/test_work_page_hardening.py`).
  Remaining: records/editions past the cap are not reachable
  from this page (search and curator pages still find them), and
  whole-shelf listings remain linear by design.

- **Reader listings truncated silently at the cap (truncation
  notes, 2026-12-15).** The work, curator-collections, and fork
  listings already said "Showing the first 100 of N", but the
  home catalog, a collection's works, a curator's catalogued
  works, the collections list, "Continue reading", and both
  search headers still cut at 100 and presented the cut as the
  whole answer -- with 125 works the catalog search header
  claimed "100 work(s) match", and a "Continue reading" whose
  100 most recent entries had no catalog record vanished even
  when older resolvable entries existed. A reader who cannot
  tell a list is partial cannot tell a work is missing from it,
  which is the same honesty failure as a wrong count. Fix:
  every capped reader listing now carries the shown-of-total
  note, with the denominator of what is listed -- distinct
  works where records dedupe (home, curator, catalog search,
  whose shown count can sit below the cap when duplicate
  records take slots), the collection's work count, current
  collections, full-text matches counted before the limit cut
  (`FullTextReport.total_hits`), and for "Continue reading"
  the entries that resolve to a record, since unresolvable
  entries are skipped and belong in neither number
  (`tests/test_reader_truncation_notes.py`). Ordering, caps,
  and what is shown are unchanged. Remaining: listings past
  the cap still offer no paging -- search is the way to the
  rest -- and the CLI search prints only its `--limit` (chosen
  by the operator, but still without a total). (Since closed
  for the home catalog, which now pages; the other capped
  listings still do not -- see the home-catalog paging entry
  below.)

- **CLI search truncated silently at `--limit` (CLI search
  truncation notes, 2026-12-15).** The reader listings learned
  shown-of-total counts (above), but `search --limit 2` over five
  matching records printed two blocks and stopped, and
  `search --full-text --limit 2` printed two hits plus only the
  scanned count -- an operator could conclude a work was absent
  from the shelf when it was merely past the cut. Fix: both modes
  state shown-of-total when more matched than the limit shows
  and stay quiet at or above the total. The catalog denominator
  counts records, because the CLI lists one block per record
  (several can describe the same work); asking for all matches
  costs no extra scan, since the search already scores every
  record before the limit cut. The full-text denominator counts
  matches found (`FullTextReport.total_hits`, already counted
  before the cut), wording that stays honest when the scan
  itself hit its cap and not every held work was searched
  (`tests/test_cli_search_truncation.py`). Remaining: listings
  past the cap still offer no paging -- raising `--limit` (or
  narrowing the search) is the way to the rest.

- **Home catalog ended at the cap (reader home catalog paging,
  2026-12-15).** The truncation notes (above) made the home
  catalog honest about its 100-work cut, but works past the cut
  were still unreachable from home -- with 125 works the last 25
  by title could only be found by searching for them, so
  browsing a shelf larger than the cap silently meant browsing
  its first page. Fix: `/?page=N` walks the same title order in
  consecutive 100-work slices (no gaps, no repeats), each page
  stating which works it shows of the distinct-work total and
  which page it is, with Previous/Next links only where such a
  page exists and carrying nothing but the page number. A
  malformed page number (non-numeric, zero, negative, decimal)
  is reported like a malformed search filter, never silently
  served as page one; a whole number past the end -- however
  many digits -- clamps to the last page, whose note says so,
  so a bookmark outlives a shrinking catalog instead of showing
  an empty catalog that looks like an empty shelf. Only the
  catalog listing pages: "Continue reading" is unchanged, no
  page dials or fetches anything, and catalog metadata is
  escaped exactly as before
  (`tests/test_reader_catalog_paging.py`). Remaining: the other
  capped listings (a curator's works, "Continue reading", both
  searches, work-page records/editions) still show their first
  100 with the total and offer no paging -- search or narrowing
  is the way to the rest there.

- **Collections list ended at the cap (reader collections paging,
  2026-12-15).** Same gap as the home catalog, one listing over:
  with 125 current collections the collections page showed the
  first 100 by name and the remaining 25 were unreachable from
  it. Fix: `/collections?page=N` walks the same name order in
  consecutive 100-collection slices, each page stating which
  collections it shows of the current-collection total and which
  page it is, Previous/Next only where such a page exists;
  malformed page numbers are reported and numbers past the end
  clamp, exactly as on the home catalog (one shared parser).
  Forked series are not part of the paged current list: they
  stay capped on the first page, and later pages state how many
  forked series are listed there instead of repeating or hiding
  them; the fork count never inflates the paged total
  (`tests/test_reader_collections_paging.py`). Remaining: the
  other capped listings (a curator's works, "Continue reading",
  both searches, work-page records/editions) still show their
  first 100 with the total and offer no paging.

- **Collection works ended at the cap (reader collection-works
  paging, 2026-12-15).** Same gap again, inside one collection:
  with 125 works listed, its page showed the first 100 in the
  curator's order and the remaining 25 were unreachable from it.
  Fix: `/collection/<id>?page=N` walks the same curator order in
  consecutive 100-work slices, each page stating which works it
  shows of the collection total and which page it is,
  Previous/Next only where such a page exists; malformed page
  numbers are reported and numbers past the end clamp, exactly
  as on the home catalog (one shared parser), and an unknown
  collection is still not found, page parameter or not. The
  total counts every listed entry, works with no local catalog
  record included, because they are listed too; the header,
  history, and fork notes stay on every page, and catalog
  metadata is escaped exactly as before
  (`tests/test_reader_collection_works_paging.py`). Remaining:
  the other capped listings (a curator's works, "Continue
  reading", full-text search, work-page records/editions) still
  show their first 100 with the total and offer no paging.

- **Catalog search ended at the cap (reader search paging,
  2026-12-15).** Same gap in search: with 125 matching works the
  page showed the first 100 matching records -- fewer lines when
  several records described one work -- and the rest were
  unreachable however the query was phrased. Fix:
  `/search?q=...&page=N` walks the distinct matching works in
  ranked order, deduplicated before slicing, each page stating
  which works it shows of the total; Previous/Next preserve the
  query and facet filters (URL-encoded, escaped as before);
  malformed page numbers are reported and numbers past the end
  clamp, one shared parser with the other listings
  (`tests/test_reader_search_paging.py`). Remaining: full-text
  search still shows its first 100 with the total (paging it
  would re-run the bounded scan), as do "Continue reading" and
  work-page records/editions.

- **Curator works ended at the cap (reader curator-works paging,
  2026-12-15).** Same gap on the curator page: with 125 works
  catalogued by one curator the page showed the first 100 by
  title and the rest were unreachable from it. Fix:
  `/curator/<key>?page=N` walks the same title order in
  consecutive 100-work slices, deduplicated by work before
  slicing so the total counts distinct works, not records, each
  page stating which works it shows of the total; Previous/Next
  only where such a page exists; malformed page numbers are
  reported and numbers past the end clamp, one shared parser
  with the other listings, and an unknown curator is still not
  found, page parameter or not. The header, key statement, and
  collections section stay on every page; the collections
  section itself stays capped at its first 100 with its total,
  unpaged, and catalog metadata is escaped exactly as before
  (`tests/test_reader_curator_works_paging.py`). Remaining:
  "Continue reading", full-text search (paging it would re-run
  the bounded scan), work-page records/editions, and a curator
  page's collections section still show their first 100 with
  the total and offer no paging (the collections section has
  since paged too; see below).

- **"Continue reading" ended at the cap (reader
  continue-reading paging, 2026-12-15).** Same gap on the home
  page, with a twist: with 125 works being read the section
  showed the first 100 resolvable entries, most recent first,
  and the rest were unreachable from it -- and the cap bound on
  entries before unresolvable ones were skipped, so 25 recent
  entries with no catalog record here shrank the section to 75
  shown of 100 resolvable. Fix: `/?reading_page=N` walks the
  resolvable entries in the same most-recent-first order in
  consecutive 100-work slices, unresolvable entries skipped
  before slicing (like duplicate records deduplicated before
  slicing elsewhere) so they never eat a slot and the total
  counts resolvable works only, each page stating which works
  it shows of the total; Previous/Next only where such a page
  exists. The parameter is `reading_page`, not `page`, because
  the home catalog below already pages as `page`: the two page
  independently, each pager's links carry the other's clamped
  page so paging one never resets the other, and with no
  reading paging in play the catalog hrefs are unchanged. A
  malformed `reading_page` is reported in the section with the
  correctly asked-for catalog still listed (mirroring the
  curator page's header and collections staying up); a
  malformed catalog `page` keeps its whole-page error and is
  reported first when both are malformed; numbers past the
  end -- however many digits -- clamp, one shared parser with
  the other listings. No page dials or fetches anything, and
  titles, authors, and bookmark notes are escaped exactly as
  before (`tests/test_reader_continue_reading_paging.py`).
  Remaining: full-text search (paging it would re-run the
  bounded scan), work-page records/editions, and a curator
  page's collections section still show their first 100 with
  the total and offer no paging (the collections section has
  since paged too; see below).

- **A curator's collections ended at the cap (reader
  curator-collections paging, 2026-12-15).** Same gap in the
  curator page's collections section: with 125 collections it
  showed the first 100 by name and the rest were unreachable
  from it -- the note only stated the total. Fix:
  `/curator/<key>?collections_page=N` walks the same name
  order in consecutive 100-collection slices, each page
  stating which collections it shows of the total;
  Previous/Next only where such a page exists. The parameter
  is `collections_page`, not `page`, because the curator's
  catalogued works below already page as `page`: the two page
  independently, each pager's links carry the other's clamped
  page so paging one never resets the other, and with no
  collections paging in play the works hrefs are unchanged. A
  malformed `collections_page` is reported in the section with
  the header, key statement, and correctly asked-for works
  still listed (mirroring "Continue reading" on the home
  page); a malformed works `page` leaves the collections
  listing, paged if their parameter was good, with its
  recovery link keeping the collections page; both malformed
  report both errors, each in its own section; numbers past
  the end -- however many digits -- clamp, one shared parser
  with the other listings, and an unknown curator is still
  not found, parameters or not. No page dials or fetches
  anything, and collection names are escaped exactly as before
  (`tests/test_reader_curator_collections_paging.py`).
  Remaining: full-text search (paging it would re-run the
  bounded scan) and work-page records/editions still show
  their first 100 with the total and offer no paging.

- **A work page's records and editions ended at the cap
  (reader work-page paging, 2026-12-15).** Same gap on the
  work page, twice over: with 125 catalog records for one
  work the page showed the first 100 metadata blocks, and
  with 125 other editions the first 100 edition lines -- the
  rest were unreachable from it, the notes only stating the
  totals. Fix: `/work/<id>?page=N` walks the records in the
  same catalog order and `?editions_page=N` walks the other
  editions, deduplicated by work before slicing so the
  total counts distinct edition works, each in consecutive
  100-entry slices stating which entries it shows of the
  total; Previous/Next only where such a page exists. The
  parameter is `editions_page`, not `page`, because the
  records above already page as `page`: the two page
  independently, each pager's links carry the other's
  clamped page so paging one never resets the other, and
  with no editions paging in play the records hrefs are
  unchanged. A malformed `page` is reported in the records
  section with the header, held/catalog-only state, progress
  form, and correctly asked-for editions still rendered
  (mirroring the curator page); a malformed `editions_page`
  likewise under "Other editions" -- shown even when there
  are no editions, as the records error is on a
  manifest-only work -- with its recovery link keeping the
  records page; both malformed report both errors, each in
  its own section; numbers past the end -- however many
  digits -- clamp, one shared parser with the other
  listings, and an unknown work is still not found,
  parameters or not. The title and readable-format decision
  still consider every record, no page dials or fetches
  anything, and catalog metadata is escaped exactly as
  before (`tests/test_reader_work_page_paging.py`).
  Remaining: full-text search alone still shows its first
  100 with the total and offers no paging (it has since
  paged too; see below).

- **Full-text search ended at the cap (reader full-text
  paging, 2026-12-15).** The last unpaged capped listing:
  with 125 held works matching inside their text, the page
  showed the first 100 hits and the rest were unreachable
  from search. The old reason for leaving it -- paging would
  re-run the bounded scan -- did not hold: the scan already
  collects and ranks every hit before its limit cuts the
  list, so asking for all of them costs no extra scan. Fix:
  `/search?q=...&full=1&page=N` walks the hits in the same
  ranked order in consecutive 100-hit slices, each page
  stating which hits it shows of the total; Previous/Next
  only where such a page exists, preserving the query and
  the full-text flag (URL-encoded, escaped as before);
  malformed page numbers are reported and numbers past the
  end clamp, one shared parser with the other listings.
  The scanned/skipped/truncated notes and the catalog-only
  note stay on every page, snippets are escaped exactly as
  before, and nothing is fetched to search
  (`tests/test_reader_fulltext_paging.py`).

- **`list` flooded the terminal (CLI list paging,
  2026-12-15).** Every reader listing and CLI `search` had
  learned to page or state shown-of-total, but `list` still
  printed every catalog record unbounded -- with 125 records
  it printed 125 lines, and near the 100k-record catalog cap
  an operator got the whole catalog in the terminal with no
  total and no way to walk it in slices (`--limit` was not
  even accepted). Fix: `list` shows one page in the same
  title order, 100 by default like the reader listings,
  `--limit`/`--offset` walk the catalog, and `--limit 0`
  shows all remaining records for whoever wants the flood.
  Tied titles get deterministic author/work/curator/record
  tie-breaks so pages never overlap or skip a record; each
  partial page states which records it shows of the total
  and the next offset, an offset past the end says so with
  the total and exits 0, negative values are refused like
  search's `--limit`, and the record line format is unchanged
  (`tests/test_cli_list_paging.py`). Remaining: other CLI
  listings (`collection list`, `key list`, `peers`) are still
  unbounded, though their underlying sets are far smaller
  than the catalog (they have since paged too; see below).

- **The other CLI listings flooded too (CLI listing paging,
  2026-12-15).** The `list` fix left its three siblings
  unbounded: with 125 seeded items each, `collection list`
  printed 500 lines, `key list` and `peers` 125 each, and
  `--limit` was not accepted by any of them. Their sets are
  smaller than the catalog but not tiny -- up to 1,000 known
  peers and 100,000 key statements -- so a flooded shelf
  still buried the operator. Fix: all three page exactly as
  `list` does (shared helpers, so the semantics cannot drift
  apart): 100 by default, `--limit`/`--offset` walk the
  listing, `--limit 0` shows all remaining items, each
  partial page states which items it shows of the total and
  the next offset, an offset past the end says so with the
  total and exits 0, negative values are refused with exit
  2, and the empty-state messages are unchanged. Existing
  orders and item lines are byte-identical, with
  deterministic tie-breaks so pages never overlap or skip:
  collections by name then curator/series/version (forked
  series after the currents, as always, each counting as
  one listing), key statements by curator key, peers oldest
  first then node key for same-second announcements. A
  multi-line entry -- a collection's series/follow/version
  lines, a fork's leader lines, a key statement's
  successor/reason lines -- is never split across pages
  (`tests/test_cli_listing_paging.py`).

- **Five CLI listings still flooded (CLI listing paging, the
  rest, 2026-12-15).** Correction: the round above was reported
  as leaving no CLI listing unbounded, and that claim was wrong.
  `trust list` (up to 10,000 blocked keys), `pledge list`,
  `holders list`, `reputation` / `reputation list`, and the
  shown rows of `health` (catalog-sized) still printed every
  entry and accepted no `--limit`. Fix: all five page through
  the same shared helpers as `list` -- 100 by default,
  `--limit` / `--offset` walk the listing, `--limit 0` shows
  all remaining entries, each partial page states which entries
  it shows of the total and the next offset, an offset past the
  end says so with the total and exits 0, negative values are
  refused with exit 2 before the empty-state message, and the
  empty-state messages and item lines are byte-identical.
  Existing orders stand, with deterministic tie-breaks so pages
  never overlap or skip: blocked keys by key, pledges by
  pledged-at then target, holder statements oldest first then
  node key, reputation by score then address, health rows by
  known copies then title then work ID. A multi-line entry --
  a pledge's target/state lines, a health row's work-ID and
  adopt/keep-pinning lines -- is never split across pages.
  Health pages its shown rows (orphans/at-risk, or every
  known work with `--all`): the summary counts and closing
  explanation still cover every row and print on every page,
  the offset-past-the-end answer included;
  the holders and reputation closing lines likewise print on
  every page. Bare `reputation` and `reputation list` both
  page, including `--limit` given before the subcommand
  (`tests/test_cli_listing_paging_rest.py`). Health's pledge
  warnings page independently too (`--pledge-limit` /
  `--pledge-offset`, same defaults and refusals), so a shelf
  with very many unkept pledges no longer prints one warning
  line per pledge on every health page
  (`tests/test_health_pledge_warning_paging.py`).

- **Punch transport amplification (integrated hole punching,
  first slice, 2026-12-15).** `punch-probe` proved a UDP path
  could open but carried nothing; serving shelf answers over
  UDP naively would have been an amplifier: one small spoofed
  request, one large fragmented catalog aimed at a victim.
  Fix: `punch-serve` serves only the exact peer named, a
  wrong/absent agreed-token HMAC proof gets silence, and no
  fragments flow until the client echoes a stateless challenge
  cookie (HMAC over source address/port, time bucket, request
  id, and path under a per-process secret) proving
  return-routability; the challenge is no larger than the
  request and paced per source. After the proof only the
  relay's five read-only paths are answered, under the HTTP
  serving rate limits, a 64 MiB body cap, a 64-fragment ACK-
  bitmap window, and bounded retransmission; malformed
  datagrams are ignored and counted, never crashed on. The
  reader side syncs through a loopback-only bridge, so
  verification is the existing HTTP sync's, and holdings name
  the punched peer stably instead of the ephemeral bridge.
  Remaining limits: rendezvous/signaling exchanges invites in band (below) but gives no standing reachability, no keepalive past
  the window (inside it, idle keepalive probes from the syncing
  side join the serving side's per-second probes; probes are
  never answered, so they add no reflection surface),
  symmetric/carrier-grade NAT may fail (relay is
  the fallback), one answer at a time with sequential fetching,
  and the path is neither anonymity nor encryption
  (`tests/test_punchtransport.py`).
- **Punch invite forgery/repointing (2026-12-15).** Replacing
  hand-copied address+token with a file invites the obvious
  attacks: repoint the address at a victim, extend the expiry,
  swap the token, or hand the reader a hostile file (oversized,
  extra fields, control characters in the note, a multicast
  address) hoping parsing dials or sprays before checking. Fix:
  the invite is signed by the curator key over every field, the
  parser is exact-field/type/bound-checked under a 16 KiB cap
  before the signature, expired/future-dated/overlong invites
  are refused, literal multicast/unspecified/broadcast
  addresses are refused, and reading dials and resolves
  nothing — refusals all land before the first datagram.
  Conflicting CLI inputs (peer/`--token` beside `--invite`) are
  errors, never silent overrides, so a signed invite cannot be
  quietly redirected by an extra argument. The file is written
  owner-only and the token is never printed or carried in error
  messages. Remaining limits: the invite is a bearer secret
  until expiry (a leak is usable; no revocation), anyone can
  sign an invite with their own key so the inviter key must be
  checked against the operator meant — `punch-invite-check
  <file> [--expect-inviter KEY]` now does that inspection
  before any dial, with the same hostile-input refusal,
  printing inviter/address/window and the bearer warning,
  dialing/resolving nothing, opening or creating no shelf,
  and refusing an expected-key mismatch instead of reporting
  ok; the same `--expect-inviter` on `punch-sync --invite`
  now enforces the expectation at dial time (mismatch refused
  before any datagram, malformed expectation or the flag
  without `--invite` a usage error before the file is read),
  closing the gap where skipping the separate check silently
  dialed whoever signed the bearer credential; the mirror
  `punch-serve --reader-invite <file> [--expect-inviter KEY]`
  (reader-issued invite naming the reader's address, so the
  serving side hand-copies no peer) enforces the same
  expectation before any socket or datagram, with conflicts
  (peer/`--token`/`--invite` beside `--reader-invite`) and a
  malformed or reader-invite-less expectation refused as
  usage errors before the file is read; the reader's half,
  `punch-sync --own-invite <file> <host:port>` (token from
  the reader-issued file, serving peer still named by hand),
  refuses `--invite`/`--token`/`--expect-inviter` beside it
  and a missing server address as usage errors before the
  file is read, and a hostile or expired own invite before
  any datagram; and the counterpart,
  `punch-invite <own-host:port> <file> --reply-to
  <received-file> [--expect-inviter KEY]` (answerer's key
  and address, received token reused, so neither side
  hand-types an address), verifies the received invite
  first — expired/tampered/oversized writes nothing —
  refuses an `--expect-inviter` mismatch before writing
  (malformed, or the flag without `--reply-to`, a usage
  error), refuses to overwrite the received file itself,
  and never outlives the invite it answers (default
  expiry is that invite's; `--minutes` past the remaining
  window refused, never silently capped), so answering
  cannot extend a bounded rendezvous; holding the
  received file already meant holding its bearer token,
  so a counterpart grants no new power, but it is another
  bearer copy until expiry — hand delivery is out of band
  (a rendezvous server is the in-band path, below), and
  symmetric/carrier-grade NAT may
  still fail (`tests/test_punch_invite.py`,
  `tests/test_punch_invite_check.py`,
  `tests/test_punch_sync_expect_inviter.py`,
  `tests/test_punch_serve_reader_invite.py`,
  `tests/test_punch_sync_own_invite.py`,
  `tests/test_punch_invite_reply_to.py`).

- **Rendezvous carrier abuse (2026-12-15).** A signaling server
  that could forge presences would repoint readers at victims,
  and one that stored introductions in plaintext would hold
  every reader's bearer token and address. Presences are signed
  by the curator key (address, encryption key, and window inside
  the signature; forged/expired/future-dated/rolled-back/
  conflicting refused, table capped and expiry-pruned, exact-key
  lookup only, no listing), introductions are the reader's
  signed invite sealed to the encryption key the presence
  vouches for (server stores ciphertext; tampered envelopes do
  not unseal), and fetching requires a fresh signed single-use
  proof from the targeted key and consumes the queue (queues
  and body size capped, requests rate-limited). Remaining
  limits: the server can withhold/delay either side, replay a
  presence inside its window, and learns announcement and
  introduction metadata; anyone can introduce themselves to an
  announced shelf, so the reader key is checked before punching
  (`tests/test_rendezvous.py`).
