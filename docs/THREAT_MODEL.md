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
- **Forged notes.** Comments and reviews are signed records bound to
  a work's hash, verified before a shelf stores or shows them, and
  bounded per work and per key. What this does not resist is honest
  spam from real keys: there is no central moderation, by design —
  each reader blocks the curators they do not want to read, and a
  blocked or revoked key's notes are purged from that shelf.
- **Search delisting.** Search runs over each node's local catalog
  copy. There is no search index to quietly edit for everyone.
- **Origin disappearance.** Once replicated, a work no longer needs
  its origin node or its curator to exist. The demo proves this.

## What it does not resist (some of it ever)

- **Universal deletion.** If every node that pinned a work deletes it
  or goes offline, the work is gone. "Uncensorable" means no single
  actor can erase a work that volunteers keep copying — not that
  copies exist by magic. Preservation still requires people. The
  `drill` command rehearses exactly this boundary (mass node loss,
  including a total-loss sub-case where the catalog record survives
  and the bytes honestly do not), but a rehearsal on one machine
  is not a network: it proves the mechanisms compose, not that
  independent copies exist.
- **A determined censor with local power.** A state can block peer
  traffic, seize a volunteer's machine, or punish hosting within its
  reach. Distribution across many jurisdictions raises the cost; it
  does not repeal physics or law where a volunteer lives.
- **Traffic observation.** Direct sync between known peers is plain
  HTTP unless the serving shelf presents a certificate
  (`serve --tls-cert/--tls-key`, or `serve --tls-auto` generating
  and reusing a self-signed pair kept owner-only in the data
  directory, peers verifying against the system trust store or a
  pinned self-signed certificate via `sync --tls-ca`; verification
  is never skipped, and half/expired/uncovered-name material or a
  missing `openssl` refuses to serve instead of falling back;
  reuse coverage is exact-entry, loosened key permissions are
  re-tightened, and the pair is only as safe as the data
  directory — whoever can write it can replace the pair, which
  peers detect as a pin failure, not prevent). On an unencrypted
  link an observer can see which nodes talk and what they fetch;
  TLS hides the content, not that two addresses talked, and plain
  HTTP serving beyond loopback warns but remains possible. `sync --proxy socks5://host:port` (likewise `fetch-list` and
  `check-address`) routes outgoing connections through a local
  SOCKS5 proxy instead — hostnames
  resolved by the proxy (`.onion` shelves reachable, peer names out
  of local DNS), redirects kept inside the proxy, environment proxy
  variables ignored, and proxy failure closed (never a direct
  fallback). That moves the observation point; it does not remove
  it: the proxy network sees the traffic, plain HTTP is readable at
  a proxy exit unless the peer is `.onion` or HTTPS, announcing a
  clearnet address still publishes where a shelf lives, and
  `fetch-list --proxy ...` and `check-address --proxy ...` take
  the same proxy under the same fail-closed rules (fetch-list's
  private-address refusal applies inside it, so a shared list
  cannot use the proxy to probe private space either). The
  handshake itself is bounded by one deadline, so a dripping
  proxy cannot pin a sync a byte at a time, and destinations are
  judged in every spelling the resolver accepts — a scoped IPv6
  destination, whose zone would be silently dropped on the wire,
  is refused rather than connected to on the proxy's link. Treat the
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
  `OPERATOR.md`) — see `ADVERSARIAL_REVIEW.md`. Local peer
  reputation (`reputation list`) remembers what this shelf itself
  observed at each address and orders dialing by it, backing off
  repeatedly failing addresses. The reputation and holdings
  files themselves are loaded as hostile input, since they
  travel in copied shelves: bounded
  scans, junk ahead of real entries cannot consume the kept
  slots, newest duplicates win, expired sightings drop on load,
  and score terms saturate so a planted counter cannot pin the
  dialing order. But whoever can write the shelf directory can
  still replace either file outright, and a file full of
  plausible fresh entries within the caps is indistinguishable
  from real observations — the damage stays bounded to dialing
  order, backoff, and health counts, never to verification.
  The reputation key is the canonical endpoint, so respelling an
  address (host case, trailing dot, default port, alternate
  IP-literal forms, path dot segments) does not shed a peer's
  backoff or score, and query-string respellings are not recorded
  at all — neither as fresh entries that evict real ones nor
  folded onto the bare address, where a hostile announcement
  could poison a healthy shelf's history.
  Reputation is never shared, because a
  gossiped score would be a Sybil and defamation machine, and it
  never substitutes for verification. But a peer can still offer
  many individually
  valid records, the default policy pins everything offered, and
  language/tag/format filters check curator-asserted metadata a
  spammer can fake — only curator/collection filters cannot be
  relabelled into passing. Pin selectively, by curator when it
  matters. A known bad curator can be blocked outright (`trust
  block <key>`): their records and collections are refused at sync
  and bundle import and purged from this shelf, so it stops
  re-serving them. Cleaning up is not priced by shelf size either:
  pruning after a purge or an `unpin` answers from maintained
  chunk reference counts, so a spammer who inflated the shelf
  cannot make freeing each work rescan every chunk ID on it,
  and finding the curator's material to purge answers from
  maintained curator indexes, so the 10,000 key statements one
  sync may carry (or the 10,000 keys in a shared blocklist) do
  not each rescan the whole catalog; a purge also drops only
  pending partials it itself unvouched, so an unrelated
  revocation cannot delete another work's resumable state. A blocklist can be shared as a signed file
  (`trust export` / `trust import`), but adoption is preview-first
  and explicit (`--apply`), because the signature proves only who
  published the list: a hostile list applied blindly would be a
  censorship tool, so nothing auto-applies or gossips, and import
  always skips your own key and the publisher's. But blocking is
  per-key, not per-person — minting a new key is free, so this
  stops a known spammer, not spam. A flood from fresh keys is
  therefore also rate-limited at first contact: one sync admits
  at most 256 never-seen curator keys and 10,000 newly accepted
  records/collections from them by default
  (`--max-new-curators-per-sync` /
  `--max-new-curator-items-per-sync`; 0 = known curators only,
  -1 = no limit), with known curators — held material, policy,
  follow/pledge, named successor — exempt from that budget. A
  known or once-admitted curator is still not uncapped: every
  curator key, known or not, may add at most 10,000 newly
  accepted records/collections in one sync
  (`--max-items-per-curator-per-sync`; 0 = no new items from any
  curator, -1 = no limit), so one leaked, rogue, or
  first-slice-admitted key cannot dump 100,000 records on a shelf
  in a single round either. Excess from either budget is
  deferred and counted in the sync report, not stored and never
  fetched, while a fresh shelf can still bootstrap a starter
  commons in one sync and a larger catalog over the next ones.
  But these are per-sync rate limits, not bans or cumulative
  caps: re-syncing blindly takes the flood in slices — read the
  deferral counts and block, pin by curator, or lower a budget
  first. Catalog-bundle import is budgeted the same way per
  import (`import-catalog --max-new-curators` /
  `--max-new-curator-items` / `--max-items-per-curator`, same
  defaults and 0/-1 semantics): importing a file is an explicit
  operator act, but the file may have been handed over by anyone,
  so one bundle may not move the catalog by more than one sync
  round may — excess is deferred and counted in the import
  report, its manifests are not kept, and importing the same
  file again admits the next slice. Item budgets alone also left
  download size unbounded — 10,000 admitted works could make one
  sync fetch and pin without limit under the default pin policy —
  so newly fetched verified chunk bytes are budgeted per sync too
  (default 2 GiB, `--max-fetch-mb-per-sync`; 0 = catalog only,
  -1 = no limit): a work whose missing chunks would exceed the
  remaining budget is deferred whole and counted
  (`deferred_fetch_works` / `deferred_fetch_bytes`), smaller
  works may still proceed, and successive syncs fetch the next
  slice. A single work larger than the budget waits for the
  operator to raise it; the cumulative bound remains the disk
  budget (`--max-storage-mb`). Re-offering material a shelf
  already holds is not a way around any of this or a CPU drain of
  its own: exact duplicates of held signed records, collections,
  key statements, peer announcements, and holder statements are
  recognised without re-verifying their signatures (the held copy
  was verified when first accepted; a same-ID record with a
  different signature is still verified and rejected), stale
  replays are refused before verification, and new material is
  verified once per sync, not twice. Forged *new* material still
  costs one verification each, bounded by the per-sync ingest
  caps.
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
  revoking it and the pseudonym is simply gone. `drill
  key-compromise` rehearses the whole sequence — junk pinning,
  revocation by sync and bundle, purge, refusal thereafter,
  successor publishing, dead-key signing refused — in temporary
  shelves; it cannot rehearse the race against a real thief or a
  shelf that never syncs.
- **Serving abuse.** `/catalog` and `/chunk/` are public by design
  (a shelf anyone may copy), so a reachable shelf paces clients:
  per-IP and global token buckets (catalog requests small, chunks
  generous), a cap on simultaneous connections taken before a
  handler thread exists (partial requests and TLS handshakes count
  against it, so slow-loris clients cannot pin unbounded threads;
  the handshake runs in the handler thread under a 60-second
  socket-inactivity bound shared by shelf, reader, and relay, never
  in the accept loop, where one idle raw connection would stall
  every later HTTPS peer), `429`/`503` with `Retry-After` for
  excess (excess HTTPS connections are closed instead), and a sync
  client that waits out pacing with bounded retries. A flood can
  still fill every connection slot for one inactivity window;
  honest peers get `503`/closed connections until it passes. Loopback is exempt by default —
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
  signature or the whole file is refused, each learnable entry
  verified and fresh, importing dials nothing); entries that
  cannot be learned regardless of signature — expired, older
  than the winner for their key, not newer than held, over the
  known-peer cap — are refused on those cheap facts before any
  verification, as are over-cap holder/key statements and sync
  material signed with a revoked key, so padding a directory,
  bundle, or sync with dead material cannot spend the shelf's
  time on signatures it would never accept (a revocation about a
  known curator is never refused by the statement cap). But a
  publisher whose judgement you import can still fill your peer
  list with Sybil shelves up to
  the cap, and exporting a directory that includes your own
  announcement links your curator key to your shelf's address —
  which is why export excludes it unless you ask.
- **Port mapping exposure.** `map-port` (UPnP, NAT-PMP with
  `--protocol nat-pmp`, or PCP with `--protocol pcp`) is an
  explicit
  operator action that publishes the shelf's sync port to the
  internet for a bounded lease; nothing maps a port on its own,
  permanent leases and privileged ports are refused, and an
  already-mapped port is reported, never stolen. But UPnP itself
  is unauthenticated: any device on the LAN can ask the router to
  open ports, with or without CypherLibrary, and a hostile LAN
  device can race the real gateway's SSDP reply (replies are
  believed only from the address they claim, on literal LAN
  space, with capped, DTD-free parsing — that bounds the damage
  to the LAN, it does not authenticate the router). NAT-PMP is
  the same shape: unauthenticated UDP to the gateway, replies
  believed only from the gateway's address/port echoing the port
  asked about, the gateway restricted to a literal local address
  so the command cannot poke an arbitrary public host, and a
  granted lease/port beyond what was asked for is deleted again
  rather than accepted. PCP is the same shape again: replies
  believed only from the gateway's address/port echoing the
  mapping nonce, protocol, and internal port, options bounded,
  result codes reported by name; the nonce that names a mapping
  for renewal/deletion is kept owner-only in
  `pcp-mapping.json` (a corrupt record fails closed instead of
  being overwritten), and it stops accidental or guessed
  deletion of another client's mapping, not a LAN device
  asking the gateway for its own. While a
  mapping lasts, anyone can reach the sync port and learn the
  catalog and fetch pinned works — that is what being a reachable
  shelf means; do not map a port for a shelf whose holdings must
  stay unlisted, and disable UPnP/NAT-PMP/PCP on the router (forwarding by
  hand instead) if LAN devices opening ports is not acceptable.
- **STUN server and spoofed replies.** `reflexive-address`
  asks a STUN server the operator names — there is no default
  server, and nothing asks on its own — so the chosen server
  learns this machine's address and that someone here is
  diagnosing NAT; pick one whose operator may know that. STUN
  over UDP is unauthenticated: the reply is believed only from
  the resolved address/port asked (connected socket, source
  checked again in code), echoing the magic cookie and the
  96-bit random transaction ID, length-exact and
  attribute-bounded under a size cap, and invalid replies are
  ignored rather than obeyed. That bounds forgery to an
  attacker who observes the request or wins a 96-bit guess; it
  does not authenticate the server, which can simply lie about
  the reflexive address. Treat the answer as a claim to
  cross-check (for example against `map-port`'s external
  address), never as proof, and never announce it as the
  shelf's address: it is a UDP mapping that may be
  endpoint-dependent and is not kept alive.
- **Hole-punch probe exposure.** `punch-probe` is an explicit
  operator action toward one named peer, with no default: for
  its capped window (at most 120 seconds) it binds a local UDP
  port, sends tiny fixed-shape probes at a capped rate, and
  thereby opens a temporary inbound UDP path to that port and
  tells the peer address this machine is here. It never replies
  to anything it receives, so it cannot be used as a reflector
  or amplifier, and received datagrams are only counted under
  size and total caps (wrong source, wrong shape, and token
  mismatch ignored and counted; the first unexpected source of
  a probe-shaped datagram is named, which is also the
  symmetric-NAT diagnostic). An agreed `--token` rides only as
  a truncated hash and is never printed or logged, but it
  filters strays rather than authenticating the peer: an
  observer can replay the hash inside the window, and without
  a token any probe-shaped datagram from the peer address
  counts, with UDP source spoofing possible where networks
  allow it — so a success is evidence a path opened, not proof
  of who is at the other end. Multicast/unspecified/broadcast
  peers are refused, so the probe cannot be aimed at spraying
  third parties; the hostname is resolved once. The window
  ending closes the socket and nothing keeps the NAT mapping
  alive.
- **Punch-transport amplification and spoofing.**
  `punch-serve` answers shelf GETs over UDP, where source
  addresses can be spoofed and a catalog answer dwarfs the
  request. Defenses, in order: only the exact peer address/port
  the operator named is served at all; a wrong/absent agreed-
  token proof gets silence; and no fragments flow until the
  client echoes a stateless challenge cookie (HMAC over source,
  time bucket, request id, path, under a per-process secret),
  proving it can receive at the claimed address — a spoofed
  source never sees the challenge, so it cannot aim a
  fragmented answer at a victim. The challenge itself is no
  larger than the request and is paced per source. After the
  proof, only the five read-only shelf paths are served, under
  the HTTP serving rate limits and a 64 MiB body cap, one
  answer at a time with bounded retransmission; malformed
  datagrams are ignored and counted. Residual exposure: an
  attacker who can observe the path can read catalog and chunks
  (the token is not encryption) and can inject fragments, which
  fail signature/hash verification at sync like any tampered
  answer; the window binds a UDP port and tells the peer this
  machine is here, as the probe does. It is not anonymity.
- **Punch invite as bearer secret.** A punch invite
  (`punch-invite`, consumed by `punch-sync --invite` /
  `punch-serve --invite` / `punch-serve --reader-invite` /
  `punch-sync --own-invite`, and answered by a counterpart
  from `punch-invite --reply-to`)
  carries the token that filters who may
  ask the serving shelf over the punched path, so whoever holds
  the file can use it until it expires (at most 24 hours; no
  revocation short of not serving with that token). It is
  written owner-only (0600, exclusively created, symlink
  refused) and no command prints the token, but delivery is out
  of band: sending it over a channel someone else reads hands
  them the rendezvous, and the signature only proves who issued
  it and that it was not repointed or extended — it encrypts
  nothing, and the token is not encryption. A hostile invite
  file is refused before any dial (16 KiB cap before parsing,
  exact fields/types, bounded control-free note,
  multicast/unspecified/broadcast literal address refused,
  expired or future-dated beyond skew refused, signature must
  verify), and reading one dials and resolves nothing; only the
  explicit punch command sends datagrams, to the address the
  signed invite names. That still means accepting an invite is
  accepting to punch toward its address: inspect it first with
  `punch-invite-check <file> [--expect-inviter KEY]`, which
  applies the same refusal, prints the inviter pseudonym and
  full key, address, window and time remaining with the bearer
  warning, and dials/resolves nothing and opens or creates no
  shelf; a mismatch against `--expect-inviter` (full key or
  its first 8+ hex characters) is refused rather than
  reported as ok, because anyone can sign an invite with
  their own key. The same `--expect-inviter` on
  `punch-sync --invite <file>` enforces the expectation at
  dial time — mismatch refused before any datagram, malformed
  expectation or the flag without `--invite` a usage error
  before the file is read — so the check is not a forgettable
  step between a bearer invite and the first datagram;
  The mirror `--expect-inviter` on
  `punch-serve --reader-invite <file>` (the reader's invite
  naming the peer the shelf punches toward) enforces the
  same expectation before serving — mismatch refused before
  any socket or datagram, malformed expectation or the flag
  without `--reader-invite` a usage error before the file is
  read, and a peer/`--token`/`--invite` beside
  `--reader-invite` likewise refused — so accepting a reader
  invite does not silently punch toward whoever signed it;
  beside the operator's own `--invite` or a hand-typed peer
  there is no reader inviter, so the flag is refused there.
  The reader presenting the token from their own invite
  (`punch-sync --own-invite <file> <host:port>`, token only,
  serving peer still named by hand) adds no new trust: the
  same hostile/expired refusal lands before any datagram,
  `--invite`/`--token`/`--expect-inviter` beside it and a
  missing server address are usage errors before the file
  is read, and the command does not prove the file is the
  reader's own — it prints the signer and the address the
  invite names, like `punch-serve --invite`. Answering a
  received invite with a counterpart (`punch-invite
  <own-host:port> <file> --reply-to <received-file>
  [--expect-inviter KEY]`, signed by the answerer's key,
  naming the answerer's address, reusing the received
  token, so neither side hand-types an address) grants no
  new power — holding the received file already meant
  holding its bearer token — but it mints another bearer
  copy of that token until expiry, delivered out of band
  like the original, so each copy is another file whose
  leak is usable. The received invite is verified first
  (expired/tampered/oversized refused, nothing written,
  token never printed), `--expect-inviter` authenticates
  whose invite is being answered (mismatch refused before
  writing naming expected versus the full actual key;
  malformed, or the flag without `--reply-to`, a usage
  error before anything is read or written), the
  counterpart file must not be the received file itself,
  and the counterpart never outlives the invite it
  answers — default expiry is that invite's expiry and
  `--minutes` past the remaining window is refused, never
  silently capped — so answering cannot extend a
  rendezvous the inviter bounded. The check proves only that that key signed
  it — the key still has to be the operator's, learned out of
  band — and a valid invite does not prove the address is
  still reachable.
- **Rendezvous carrier.** A shelf may opt in to a
  rendezvous/signaling server (`rendezvous-serve` /
  `rendezvous-announce` / `rendezvous-introduce` /
  `rendezvous-fetch`): it posts a signed, expiring presence
  naming its reflexive address, fetched by exact curator key
  only (no listing), and readers post their punch invite sealed
  to an encryption key the signed presence vouches for, so the
  server stores opaque ciphertext — it cannot forge a presence
  (signed; rollback and conflicting reposts refused), cannot
  read an introduction (sealed; token, reader address, and
  reader key stay inside), and hands introductions only to the
  targeted key proving itself with a fresh signed, single-use
  proof, consuming the queue. It can withhold, delay, or drop
  presences and introductions, replay a presence inside its
  window (a stale address the punch then fails against), and
  learns metadata: announcing keys, introduction targets,
  timing, and posting addresses — HTTPS to the server hides
  that from the path, not from the server. Posting a presence
  is public to anyone who knows the key and asks that server,
  and anyone can introduce themselves to an announced shelf,
  so the shelf checks the reader key (`--expect-inviter`)
  before punching; fetched invites are written owner-only and
  remain bearer secrets until expiry. Tables, queues, body
  size, and request rate are capped and everything is in
  memory, so a restart forgets every presence.
- **Relay carrier.** A shelf behind carrier-grade/double NAT may
  serve through a relay (`relay-serve` / `serve --via-relay`): it
  dials out, long-polls for peer requests, and answers through the
  relay, so peers sync from `<relay>/s/<shelf-id>`. The relay is
  a carrier, not an authority: it sees the catalog and chunks it
  carries (HTTPS to the relay encrypts the path, not the relay's
  own view) and can withhold, delay, or drop answers, but forged
  answers fail signature/hash verification at the syncing peer.
  Registration requires the operator's token, so the relay is not
  an open proxy; a shelf id is derived from its secret, so
  claiming an announced id with another secret is refused even
  after the relay prunes the shelf or restarts (the relay keeps
  no tombstones — the id itself proves the claim)
  (owner-only in `relay.json`, never in a backup), peer paths are
  allowlisted to the five read-only shelf paths, and shelves,
  queues, answer sizes, and per-client rates are capped at the
  relay while the shelf applies its own limiter before answering.
  Handler threads and socket inactivity are bounded too (peer
  waits and long-polls hold their handler, so an uncapped relay
  would let a flood or slow-loris clients pin unbounded threads),
  hostile field types in relay requests are refused rather than
  crashed on, and `relay.json` is written atomically and kept
  owner-only, tightened on load if a copy arrived wider.
  It is not anonymity: the relay knows the shelf's address, and
  peers learn the relay's. A relay operator who logs or censors
  is a reason to choose another relay — or several shelves, so no
  one carrier is load-bearing.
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
  The file itself is loaded as hostile input (it can arrive via a
  restored backup or copied shelf): size-capped before parsing,
  deeply nested JSON refused instead of crashing the reader,
  inconsistent or far-future-dated entries refused, the newest
  duplicate kept; saving goes through an exclusively created 0600
  temporary file renamed over it, so a planted symlink at a
  predictable temporary name cannot redirect the write onto
  another file. The residual risk is local: anyone who can write
  the shelf directory can still replace `reading.json` outright —
  they can also replace the shelf — so the file is trusted exactly
  as far as the directory is. Display settings (`display.json`:
  text size, typeface, line spacing, theme, reading width, text
  alignment, and paragraph spacing) get the same
  treatment: personal, local, never synced or bundled, loaded as
  hostile input — size-capped, exactly the written fields holding
  allowlisted words or the defaults whole (a file from before line
  spacing, holding exactly the two older fields, from before the
  theme, holding exactly three, from before the reading width,
  holding exactly four, from before text alignment, holding
  exactly five, or from before paragraph spacing, holding
  exactly six, loads with the defaults it predates; any other
  omission or extra field falls back whole),
  so a planted value shaped like CSS is refused as a word
  and never reaches the stylesheet — saved owner-only
  through an exclusively created temporary file, and changing them
  requires the same per-process form token as progress, so another
  website cannot restyle someone's reader by posting to 127.0.0.1.
- **Shelf state files.** A shelf directory travels (backups,
  copied folders), so its JSON state and chunk files are loaded as
  hostile input: size-capped before parsing under the same limit
  the audit tools apply, deeply nested JSON refused instead of
  crashing the shelf, fail-closed files refusing startup by name.
  Links are never followed on this surface: presence is judged by
  `lstat`, a symlink at a state file's name (dangling, or pointing
  at an empty trust list elsewhere) is a named refusal rather than
  absent or trusted state, `reading.json` and `relay.json` obey
  the same rule, and `chunks/` as a symlink or plain file refuses
  startup and saving alike — the prune that keeps dropped chunks
  from resurrecting must never run in a directory a link names.
  That refusal covers malformed entries inside them, not only
  unparseable files: a declined entry that is not a work ID, an
  unhashable trust entry, a future-dated key statement or pledge,
  and raw entry counts past each file's cap are all named startup
  refusals rather than silent drops, truncations, or tracebacks,
  and derived files load under bounded scans (`peers.json`
  included) so a planted file cannot make startup verify an
  unbounded list. Signed peer names and policy entries carrying
  terminal control or bidi characters are refused before they can
  reach the operator's screen — and so is signed catalog text
  itself (record title/author/tags/license, collection
  name/description), which every syncing shelf prints in its
  terminal and reader; the CLI also sanitizes what it prints, so
  a shelf written before that validation cannot repaint the
  screen either. Unicode spaces and joiners stay allowed: they
  are typography, not controls.
  Saving replaces each file atomically through an exclusively
  created temporary file, so a symlink planted at a state or chunk
  file's name is replaced itself rather than followed onto another
  file, and a crash mid-save leaves the previous file whole. File
  paths handed to the CLI get the same treatment: an output write
  never follows a symlink planted at the output name (a
  `bundle.json` link to the curator key must not erase the key),
  a FIFO at an output or input name refuses instead of hanging
  the command, and `add` refuses a device rather than reading it
  without end; overwriting a plain regular file and reading
  through an operator-named symlink to one stay allowed. The
  residual risk is the directory itself: anyone who can write it
  can replace the shelf wholesale.
- **Deeply nested JSON.** `[[[...]]]` is the cheapest hostile
  payload there is: past a few thousand levels the parser itself
  exhausts its stack, and a few hundred levels hidden inside an
  otherwise valid entry used to crash later recursive handling
  (canonicalisation deep-copies) even though it parsed. Every
  JSON ingest path — peer answers, bundles, commons packages,
  directories, fetch lists, blocklists, backup manifests, relay
  bodies and answers, the address probe, PCP state, `relay.json`,
  and the state files above — now shares one depth cap (100
  levels; legitimate shapes nest a handful), so over-nested JSON
  is each surface's ordinary refusal, never a traceback.
  `relay.json` is additionally size-capped before parsing. What
  remains is cost within the caps: a large but shallow document
  is still parsed into memory, bounded by each surface's size
  cap, not streamed.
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
  still verify, and dropped when a work leaves the shelf. Each
  persisted entry is HMAC-authenticated under a random local key
  that never travels with the index, because byte verification
  proves the book, not that cached segments came from it: a copied
  or planted index cannot attribute invented text to a verified
  work or hide its real text behind empty segments. Whoever can
  read the whole shelf directory can read that key and forge
  entries, as they can replace any state file. What remains is cost: a first search over a shelf of large
  hostile books makes its owner wait, bounded by the caps, not
  hang.
- **Hostile catalog bundles.** A bundle file is untrusted input:
  import caps its size and section counts, verifies every record,
  collection, and announcement, keeps a manifest only when a
  verified record vouches for it, and ignores fields claiming to be
  keys, chunks, or pins — importing pins, fetches, and dials nothing.
  A bundle can still carry many individually valid records from
  curators you have no reason to trust, but the per-import intake
  budgets (the spam limit above) defer whatever one file may not
  admit at once, and its peer announcements say where shelves
  live, like any announcement. Import bundles from people whose
  judgement you mean to take, and read the import report's
  rejected and deferred counts before importing again.
- **Hostile starter-commons packages.** A commons package
  (`commons verify/adopt`) is untrusted input with a persuasive
  shape — a named collection, a works list, totals — so verify
  caps its size before parsing, refuses unknown fields instead of
  ignoring them, signature-verifies every embedded record and
  collection, matches the header and works list against the
  signed collection and each work's signed record (license and
  provenance included), recomputes the totals, and refuses a
  bundle smuggling peer announcements, holder statements, key
  statements, or material from other collections. Strictness
  reaches inside the embedded entries (unknown fields, lying
  derived IDs, malformed empty sections, forked history,
  invisible license text), deeply nested JSON is reported rather
  than crashing the parser, and the refusal report is bounded so
  a hostile file cannot flood the terminal. The embedded
  sections are capped by what the package describes (one record
  and one manifest per listed work, one collection per version
  up to the header's) and entries that cannot belong are refused
  before any signature verification or Merkle recomputation, so
  a small package cannot make verify burn CPU on a flood of
  forged material it was never going to accept; material that
  could belong is still verified exactly as before. Adopt refuses
  a problem package whole — nothing imported or pledged — and
  dials nothing; it also refuses a package the shelf has already
  moved past or holds one fork branch of, since the pledge would
  otherwise commit to a different list than the one described. What verify cannot do is make the claims true:
  a curator can sign a false "public domain" line, and the package
  then proves exactly who claimed it. Adopting is a pledge, so it
  also commits disk on the next sync; read the verified totals
  and licenses before adopting, as with a blocklist.
- **The classics list is a claim, not a clearance.**
  `commons classics` names public-domain works and states each
  rights basis (author dead since 1955 or earlier, life-plus-70
  expired), but it bundles no text and points at no copies, so
  it cannot make the copy an operator actually adds free to
  copy: a modern translation, edited apparatus, or typesetting
  of a public-domain work can still be copyrighted, and rights
  terms vary by jurisdiction. The list says so on every entry;
  the operator must check the edition in hand and state what
  it is in the record's license and provenance, where the
  claim is signed and checkable by the next volunteer.
  `commons classics --publish` matches held works to the list
  by stated title and author, so a mislabeled or substituted
  copy can be signed into the classics collection; publishing
  asserts the operator checked the edition in hand, and the
  signature proves that curator claim — never that the bytes
  are the classic or that the edition is free to copy.
  Followers should read the records' license and provenance
  before pinning, as with any collection.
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
  recovers text, image references, and internal link
  targets only: scripts and styles never reach the page, nothing
  external is loaded, and a link is clickable only when it
  resolves inside the archive to a chapter of the reading order
  (the anchor is built from that chapter index; the book's href
  is cleared after vetting, so a hostile book cannot turn the
  reader into a signpost to an external address, a scheme, or a
  file outside the reading order),
  extracted words and image alt text are escaped like catalog
  metadata, chapter/byte/text caps bound decompression, spine and
  image hrefs may not escape the archive or point outside it, and
  entity declarations refuse that chapter while the rest of the
  book reads. Table cells get no extra power: their words are
  escaped and their links vetted exactly like a paragraph's,
  cells per row are capped (the excess merges into the last
  cell), ``colspan``/``rowspan`` survive only as bounded
  integers (grid at most 64 columns, rowspan at most 1,000,
  non-integer spans read as one, rendered from the integer never
  from the book's attribute text), so a hostile table cannot
  claim a layout wider or taller than the reader renders, nor
  inject through a span attribute. Stated text alignment
  survives only as one of six allowlisted words (the logical
  ``start``/``end`` included, kept as stated and set by the
  browser against the block's direction; ``align="start"``,
  ``match-parent``, and ``justify-all`` state nothing), parsed
  out of an inline ``style``/``align`` attribute or a
  stylesheet rule (looked up through a per-chapter index —
  same-selector rules collapsed, the rest bucketed by property,
  id, and rarest class — so 2,000 rules over a chapter of small
  paragraphs cannot hang the reader),
  and a stated text direction only as ``rtl``/``ltr``, parsed
  out of a ``dir`` attribute or a CSS ``direction``
  declaration under the same cascade (CSS beating the hint;
  ``direction`` inherits with ``ltr`` its initial value,
  so a stated ``initial`` states that ``ltr`` again,
  carried so a nested reset inside an ``rtl`` container
  keeps its own direction, a stated ``inherit``/``unset``
  keeps the enclosing value over a ``dir`` hint beside
  it, and ``revert``, a keyword beside another or twice,
  quoted or functional values, and vendor-prefixed
  spellings state nothing — only the two fixed words are
  ever kept, so no book CSS text reaches the page; the
  value only governs the directionality of content the
  reader already renders, the bidirectional algorithm
  itself being the browser's; ``dir="auto"`` and invalid
  values state nothing, and
  ``<bdi>``/``<bdo>`` are never read), the
  reader emitting one fixed ``dir`` attribute on the block,
  cell, or run, and a stated first-line indent only as
  ``indent``/``hanging``, parsed out of a CSS ``text-indent``
  declaration under the same cascade (only the sign survives,
  shown at one fixed indent; a stated zero switches an
  inherited indent off, a unitless nonzero value and the
  ``hanging``/``each-line`` keywords state nothing), and
  preserved line breaks only as one allowlisted
  ``white-space`` word (``pre``/``pre-wrap``/``pre-line``/
  ``break-spaces``) on the block, parsed out of a CSS
  ``white-space`` declaration under the same cascade (a
  stated ``normal``/``nowrap`` switches inherited
  preservation off and flattens even a ``pre`` block, which
  otherwise preserves its breaks unstated; the breaks and
  indentation survive in the extracted text under a bound —
  edge blank lines dropped, at most one empty line in a row
  — and the reader emits one fixed ``white-space:pre-wrap``
  around escaped text; a ``white-space`` on an inline
  element or a table cell and the
  ``white-space-collapse`` longhand state nothing), and an author's ``<br>`` line breaks only as
  breaks between cleaned lines in the extracted text (edge
  breaks dropped, a run of breaks at most one empty line,
  so a hostile block cannot flood the page with emptiness;
  the reader emits one fixed ``white-space:pre-line`` around
  escaped text and no attribute of the element is read);
  the book's CSS text itself is never copied to the page, a
  linked sheet loads only from inside the archive under count
  and byte caps (external/escaping references and
  manifest-contradicted members load nothing, ``@import`` is
  skipped whole), and only simple element/class/id selectors
  and the ``text-align``/``text-align-last``/
  ``vertical-align``/``list-style``/
  ``list-style-type``/
  ``font-style``/``font-weight``/``text-decoration``/
  ``text-decoration-line``/``text-decoration-style``/
  ``text-decoration-thickness``/
  ``text-decoration-color``/
  ``text-decoration-skip-ink``/``text-underline-offset``/
  ``text-underline-position``/``text-emphasis-style``/
  ``text-emphasis-color``/``text-emphasis-position``/
  ``text-emphasis``/``color``/
  ``text-transform``/``font-variant``/``font-variant-caps``/
  ``font-variant-numeric``/``font-variant-ligatures``/
  ``font-variant-position``/
  ``font-variant-east-asian``/
  ``font-variant-alternates``/``font-kerning``/
  ``text-justify``/``line-break``/
  ``hanging-punctuation``/``font-synthesis``/
  ``font-synthesis-weight``/
  ``font-synthesis-style``/
  ``font-synthesis-small-caps``/
  ``font-synthesis-position``/
  ``text-wrap``/``text-wrap-mode``/
  ``text-wrap-style``/``font-optical-sizing``/
  ``font-variant-emoji``/``text-rendering``/
  ``ruby-position``/``ruby-align``/
  ``ruby-overhang``/``ruby-merge``/
  ``tab-size``/
  ``caption-side``/
  ``empty-cells``/``border-collapse``/
  ``table-layout``/``border-spacing``/
  ``list-style-position``/``text-overflow``/
  ``font-size-adjust``/``text-spacing-trim``/
  ``text-autospace``/``unicode-bidi``/
  ``image-rendering``/``object-fit``/
  ``object-position``/
  ``aspect-ratio``/
  ``image-orientation``/
  ``box-sizing``/
  ``text-size-adjust``/
  ``quotes``/
  ``forced-color-adjust``/
  ``print-color-adjust``/
  ``accent-color``/
  ``color-scheme``/
  ``caret-color``/
  ``width``/``max-width``/``min-width``/
  ``height``/``max-height``/``min-height``/
  ``inline-size``/``max-inline-size``/
  ``min-inline-size``/``block-size``/
  ``max-block-size``/``min-block-size``/
  ``letter-spacing``/
  ``word-spacing``/
  ``direction``/``text-indent``/``white-space``/``font-size``/
  ``font-family``/
  ``font-stretch``/``hyphens``/``overflow-wrap``/``word-wrap``/``word-break``/``writing-mode``/
  ``text-orientation``/``text-combine-upright``/
  ``float``/``clear``/``break-before``/``break-after``/
  ``break-inside``/``page-break-before``/
  ``page-break-after``/``page-break-inside``/
  ``orphans``/``widows``/``column-count``/``column-width``/``columns``/
  ``column-rule``/``column-rule-width``/
  ``column-rule-style``/``column-rule-color``/
  ``column-gap``/``gap``/``column-span``/``column-fill``/
  ``line-height``/
  ``display``/``visibility``/``opacity`` and the
  margin/padding longhands
  properties
  are read, so alignment/position/marker/emphasis cannot
  smuggle declarations —
  or a fetch — into the reader. Emphasis
  likewise survives only as a subset of {``em``, ``strong``,
  ``sub``, ``sup``, ``code``, ``small``, ``s``, ``mark``,
  ``q``, ``abbr``, ``dfn``, ``cite``, ``kbd``, ``var``,
  ``ins``, ``samp``, ``upper``, ``lower``, ``capitalize``,
  ``small-caps``, ``all-small-caps``, ``spaced``,
  ``word-spaced``, ``large``, ``mono``, ``rtl``, ``ltr``,
  ``float-left``, ``float-right``, ``condensed``,
  ``expanded``, ``hyphens-auto``, ``hyphens-none``,
  ``overflow-wrap-break-word``,
  ``overflow-wrap-anywhere``, ``word-break-all``,
  ``word-break-keep-all``,
  ``decoration-double``, ``decoration-dotted``,
  ``decoration-dashed``, ``decoration-wavy``,
  ``decoration-thickness-004``,
  ``decoration-thickness-006``,
  ``decoration-thickness-009``,
  ``decoration-thickness-013``,
  ``decoration-thickness-019``,
  ``decoration-thickness-028``,
  ``decoration-thickness-from-font``,
  ``writing-vertical-rl``, ``writing-vertical-lr``,
  ``writing-horizontal-tb``, ``orientation-upright``,
  ``orientation-mixed``, ``orientation-sideways``,
  ``combine-all``, ``combine-none``,
  ``combine-digits-2``, ``combine-digits-3``,
  ``combine-digits-4``,
  ``decoration-color:<colour>``,
  ``decoration-skip-ink-none``,
  ``decoration-underline-offset:<offset>``,
  ``text-color:<colour>``, ``numeric:<setting>``,
  ``ligatures:<setting>``,
  ``variant-position:<position>``,
  ``kerning:<setting>``,
  ``text-justify:<setting>``,
  ``line-break:<setting>``,
  ``hanging-punctuation:<tokens>``,
  ``font-synthesis:<tokens>``,
  ``text-wrap:<setting>``,
  ``font-optical-sizing:<setting>``,
  ``font-variant-emoji:<setting>``,
  ``text-rendering:<setting>``,
  ``ruby-position:<position>``,
  ``ruby-align:<alignment>``,
  ``ruby-overhang:<value>``,
  ``ruby-merge:<value>``,
  ``tab-size:<size>``,
  ``caption-side:<side>``,
  ``empty-cells:<value>``,
  ``border-collapse:<value>``,
  ``table-layout:<value>``,
  ``border-spacing:<value>``,
  ``list-style-position:<value>``,
  ``text-overflow:<value>``,
  ``font-size-adjust:<value>``,
  ``text-spacing-trim:<value>``,
  ``text-autospace:<value>``,
  ``unicode-bidi:<value>``,
  ``image-rendering:<value>``,
  ``object-fit:<value>``,
  ``object-position:<value>``,
  ``aspect-ratio:<value>``,
  ``image-orientation:<value>``,
  ``box-sizing:<value>``,
  ``text-size-adjust:<value>``,
  ``quotes:<value>``,
  ``forced-color-adjust:<value>``,
  ``print-color-adjust:<value>``,
  ``accent-color:<value>``,
  ``color-scheme:<value>``,
  ``caret-color:<value>``,
  ``lang:<tag>``}
  parsed
  out of
  ``<em>``/``<i>``/``<strong>``/``<b>``/``<sub>``/``<sup>``/
  ``<code>``/``<small>``/``<s>``/``<del>``/``<strike>``/
  ``<mark>``/``<q>``/``<abbr>``/``<dfn>``/``<cite>``/``<kbd>``/
  ``<var>``/``<ins>``/``<samp>`` tags (``cite``/``title``/
  ``datetime`` attributes are never read),
  ``vertical-align: super``/``sub``/``baseline``,
  ``text-decoration`` lines (``line-through``/``underline``/
  ``overline``/``none``),
  ``text-decoration-style`` declarations — the style word
  in the shorthand included — reduced to double, dotted,
  dashed, or wavy (``solid`` switching an enclosing style
  back to the plain line; unknown values not read; the
  reader emits only the one fixed declaration each value
  names, on the element carrying the line), and
  ``text-decoration-thickness`` declarations — the
  thickness token in the shorthand included — reduced to
  ``from-font`` or one of a few fixed em steps (the
  stated length/percentage converted approximately,
  clamped, and bucketed at extraction, never kept;
  ``auto`` switching an enclosing thickness back to the
  usual weight; zero, negative, unitless, non-finite,
  and vendor-prefixed values not read; the reader
  re-checks the allowlist and emits only the one fixed
  declaration each step names, on the element carrying
  the line),
  ``text-decoration-color`` declarations — the colour
  token in the shorthand included — reduced to one
  canonical colour (an allowlisted named colour,
  ``transparent``, or a lowercase ``#rrggbb`` hex value;
  ``currentcolor`` switching an enclosing colour back to
  the usual one; functional colours, alpha hex forms,
  system colours, and ``inherit``/``unset`` not read, an
  unread longhand colour stating nothing while the line
  beside it still shows and a shorthand naming one
  stating nothing; the reader re-validates the colour
  and emits only the one fixed declaration it names, on
  the element carrying the line, so no CSS text from
  the book reaches the page),
  ``text-decoration-skip-ink`` declarations reduced to
  ``none`` alone (``auto`` switching an enclosing
  ``none`` back to the usual breaking around
  descenders; ``all``/``inherit``/``unset``/``initial``,
  functional values, and vendor-prefixed spellings not
  read, an unread value stating nothing while the line
  beside it still shows; the reader re-checks the one
  marker by exact membership and emits only the one
  fixed declaration it names, on the element carrying
  the line, so no CSS text from the book reaches the
  page),
  ``text-underline-offset`` declarations reduced to
  one canonical bounded em value (a stated length or
  percentage converted approximately and rounded to
  the nearest hundredth at extraction, kept only
  between -0.5em and 1em; ``auto`` switching an
  enclosing offset back to the usual distance; a
  stated offset beyond either bound, unitless
  nonzero, ``from-font``, ``inherit``/``unset``/
  ``initial``, functional values, non-finite
  amounts, and vendor-prefixed spellings not read, an
  unread value stating nothing while the line beside
  it still shows; the reader re-validates the offset
  and emits only the one fixed declaration it names,
  on the element carrying the line, so no CSS text
  from the book reaches the page),
  ``text-underline-position`` declarations reduced to
  one allowlisted keyword or keyword pair in canonical
  single-spaced lowercase form (``under``/``left``/
  ``right`` alone or ``under left``/``under right``;
  ``auto`` switching an enclosing position back to
  the usual side; ``from-font``, ``inherit``/
  ``unset``/``initial``, functional values, a keyword
  named twice, a pair the property does not allow,
  and vendor-prefixed spellings not read, an unread
  value stating nothing while the line beside it
  still shows; the reader re-validates the position
  against the allowlist and emits only the one fixed
  declaration it names, on the element carrying the
  line, so no CSS text from the book reaches the
  page),
  ``text-emphasis-style``/``text-emphasis-color``/
  ``text-emphasis-position`` declarations (and the
  ``text-emphasis`` shorthand, expanded to the
  style and colour longhands it resets together in
  declaration order; it names no position, so it
  neither states nor resets where the marks sit)
  reduced to
  one allowlisted
  fill and/or shape keyword in canonical
  single-spaced lowercase form (``filled``/``open``
  and/or ``dot``/``circle``/``double-circle``/
  ``triangle``/``sesame``; ``none`` switching
  enclosing marks back off) and one canonical
  bounded colour (an allowlisted named colour,
  ``transparent``, or a ``#rrggbb`` hex value;
  ``currentcolor``/``initial`` switching an
  enclosing colour back off) and one allowlisted
  position keyword or pair in canonical
  single-spaced lowercase form (``over``/``under``
  alone or before ``right``/``left``, the vertical
  keyword first however the book ordered them, a
  bare ``over``/``under`` kept as stated; a bare
  ``right``/``left``, ``none`` as a position, a
  keyword named twice, a pair the property does
  not allow, and an extra keyword not read) — the
  string form,
  ``inherit``/``unset``/``initial`` as the whole
  shorthand, functional values, alpha hex forms,
  system colours, a fill or shape named twice,
  ``none`` beside another keyword, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside it
  still show and a shorthand naming one stating
  nothing at all; the reader re-validates the style
  and the position against the allowlist and the
  colour to its canonical form and emits only the
  fixed declarations they name, so no CSS text
  from the book reaches the page,
  ``color`` declarations reduced to one canonical
  colour (an allowlisted named colour or a lowercase
  ``#rrggbb`` hex value; ``transparent`` never kept,
  so stated words cannot be made invisible;
  ``initial`` switching an enclosing colour back to
  the usual one; ``currentcolor``/``inherit``/
  ``unset`` keeping the enclosing colour; functional
  colours, alpha hex forms, and system colours not
  read, an unread value stating nothing while the
  words beside it still show; a colour stated on the
  chapter's html/body not read; the reader
  re-validates the colour and emits only the one
  fixed declaration it names, so no CSS text from
  the book reaches the page),
  ``font-style``/``font-weight`` declarations reduced to
  on/off states, ``text-transform`` declarations reduced
  to one of three fixed showings, ``font-variant``/
  ``font-variant-caps`` declarations reduced to one of two
  fixed small-caps showings, and
  ``font-variant-numeric`` declarations reduced to the
  allowlisted figure/spacing/fraction keywords beside
  ``ordinal``/``slashed-zero`` in canonical form, at most
  one from each pair (``normal`` switching an inherited
  setting back to the usual figures; a conflicting or
  duplicated keyword, ``normal`` beside another keyword,
  ``inherit``/``unset``, and functional values not read,
  an unread value stating nothing while the numbers
  beside it still show), and
  ``font-variant-ligatures`` declarations reduced to the
  allowlisted common/discretionary/historical/contextual
  keywords, each stated on or off, in canonical form, at
  most one from each pair (``none`` every ligature off,
  carried as stated; ``normal`` switching an inherited
  setting back to the usual joining; a conflicting or
  duplicated keyword, ``normal`` or ``none`` beside
  another keyword, ``inherit``/``unset``/``initial``, and
  functional values not read, an unread value stating
  nothing while the words beside it still show), and
  ``font-variant-position`` declarations reduced to
  the one allowlisted ``sub``/``super`` keyword
  (``normal`` switching an inherited position back to
  the usual baseline; a multiple keyword, ``normal``
  beside another keyword, ``inherit``/``unset``/
  ``initial``, and functional values not read, an
  unread value stating nothing while the words beside
  it still show), and
  ``font-variant-east-asian`` declarations reduced to
  the allowlisted variant/width/ruby keywords in
  canonical form, at most one variant and one width
  beside ``ruby`` (``normal`` switching an inherited
  setting back to the usual forms; two variants or
  two widths, a duplicated keyword, ``normal``
  beside another keyword, ``inherit``/``unset``/
  ``initial``, and functional values not read, an
  unread value stating nothing while the words beside
  it still show), and
  ``font-variant-alternates`` declarations reduced
  to ``historical-forms`` or the allowlisted
  stylistic/styleset/character-variant/swash/
  ornaments/annotation functions in canonical form,
  at most one of each, each feature-value name a
  strictly bounded identifier (ASCII letters,
  digits, hyphen, underscore; not starting with a
  digit; 32 characters at most; at most eight names
  in a list), rebuilt here so no quoted, escaped, or
  hostile name can ride (``normal`` switching an
  inherited setting back to the usual forms;
  ``historical-forms`` or ``normal`` beside another
  value, a function or name twice, an overlong or
  overfull name, ``inherit``/``unset``/``initial``/
  ``revert``, and other functional values not read,
  an unread value stating nothing while the words
  beside it still show; the ``font-variant``
  shorthand expanded to the caps, numeric,
  ligature, position, east-asian, and alternates
  longhands it resets together — ``none`` alone
  stating ligatures off with the other five reset,
  ``historical-forms`` its one alternates token and
  a functional alternates value there stating
  nothing at all — declaration order and
  ``!important`` deciding per longhand, a shorthand naming another
  sub-property stating nothing at all; the reader
  re-validates each setting against its allowlist and
  emits only the one fixed declaration it names, so no
  CSS text from the book reaches the page), and
  ``font-kerning`` declarations reduced to the one
  allowlisted ``normal``/``none`` keyword
  (``auto`` switching an inherited setting back to
  the usual one; a multiple keyword, ``auto``
  beside another keyword, ``inherit``/``unset``/
  ``initial``/``revert``, quoted and functional
  values, and vendor-prefixed spellings not read,
  an unread value stating nothing while the words
  beside it still show; kerning is no part of the
  ``font-variant`` shorthand and the ``font``
  shorthand is not read, so neither resets it
  here; the reader re-validates the setting and
  emits only the one fixed declaration it names),
  and ``text-justify`` declarations reduced to the
  one allowlisted ``inter-word``/``inter-character``/
  ``none`` keyword (``auto`` — the initial setting,
  which ``initial`` also states — switching an
  inherited setting back to the usual spreading,
  ``inherit``/``unset`` stating nothing and keeping
  the enclosing setting; a multiple keyword,
  ``auto`` beside another keyword, ``revert``,
  quoted and functional values, and vendor-prefixed
  spellings not read, an unread value stating
  nothing while the words beside it still show; the
  reader re-validates the setting and emits only
  the one fixed declaration it names, so a forged
  marker value never reaches the page),
  and ``line-break`` declarations reduced to the
  one allowlisted ``loose``/``normal``/``strict``/
  ``anywhere`` keyword (``auto`` — the initial
  setting, which ``initial`` also states —
  switching an inherited setting back to the usual
  breaking, ``inherit``/``unset`` stating nothing
  and keeping the enclosing setting; a multiple
  keyword, ``auto`` beside another keyword,
  ``revert``, quoted and functional values, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside it
  still show; the reader re-validates the setting
  and emits only the one fixed declaration it
  names, so a forged marker value never reaches
  the page),
  and ``hanging-punctuation`` declarations
  reduced to the allowlisted ``first``,
  ``allow-end``/``force-end``, and ``last``
  keywords in canonical combination (``none`` —
  the initial setting, which ``initial`` also
  states — switching an inherited setting back
  to the usual margins, ``inherit``/``unset``
  stating nothing and keeping the enclosing
  setting; the conflicting pair, a keyword
  twice, ``none`` beside another keyword,
  ``revert``, quoted and functional values, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside
  it still show; the reader re-validates the
  setting and emits only the one fixed
  declaration it names, so a forged marker value
  never reaches the page),
  and ``font-synthesis`` declarations reduced to
  the allowlisted ``none``, ``weight``, ``style``,
  ``small-caps``, and ``position`` keywords in
  canonical combination, and its
  ``font-synthesis-weight``/``-style``/
  ``-small-caps``/``-position`` longhands to the
  allowlisted ``auto``/``none`` per component, the
  shorthand expanded to the four longhands it
  resets together so declaration order decides
  between them (``weight style`` — the initial
  setting, which ``initial`` also states —
  switching an inherited setting back to the
  usual faking, a longhand's ``initial`` stating
  its own initial component, ``inherit``/``unset``
  stating nothing and keeping the enclosing
  component; a
  keyword twice, ``none`` beside another keyword,
  ``revert``, quoted and functional values, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside
  it still show; the reader re-validates the
  setting and emits only the one fixed
  declaration it names, so a forged marker value
  never reaches the page),
  and ``text-wrap`` declarations reduced to the
  allowlisted ``nowrap``, ``balance``, ``pretty``,
  and ``stable`` keywords, and its
  ``text-wrap-mode``/``text-wrap-style``
  longhands to the allowlisted mode
  (``wrap``/``nowrap``) and style (``auto``/
  ``balance``/``pretty``/``stable``) keywords,
  the shorthand expanded to the two longhands it
  resets together so declaration order decides
  between them (``wrap`` with ``auto`` — the
  initial pair, which ``initial`` also states —
  switching an inherited setting back to the
  usual wrapping, ``inherit``/``unset`` stating
  nothing and keeping the enclosing component; a
  combined two-keyword statement, a keyword
  twice, a keyword of the other component,
  ``revert``, quoted and functional values, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside
  it still show; the reader re-validates the
  setting and emits only the fixed
  declaration(s) it names, so a forged marker
  value never reaches the page),
  and ``font-optical-sizing`` declarations
  reduced to the one allowlisted ``auto`` or
  ``none`` keyword (``auto`` — the initial
  setting, which ``initial`` also states — and
  ``none`` each riding as stated over
  inheritance, ``inherit``/``unset`` stating
  nothing and keeping the enclosing setting; a
  multiple keyword, a keyword twice, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside
  it still show; the reader re-validates the
  setting and emits only the one fixed
  declaration it names, so a forged marker
  value never reaches the page), and
  ``font-variant-emoji`` declarations reduced
  to the one allowlisted ``normal``, ``text``,
  ``emoji``, or ``unicode`` keyword (``normal``
  — the initial setting, which ``initial`` also
  states — and each other setting riding as
  stated over inheritance, ``inherit``/``unset``
  stating nothing and keeping the enclosing
  setting; a multiple keyword, a keyword twice,
  ``revert``, quoted and functional values, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside
  it still show; the ``font-variant``
  shorthand's own emoji keywords and its
  resetting of this setting not modelled; the
  reader re-validates the setting and emits
  only the one fixed declaration it names, so a
  forged marker value never reaches the page),
  and ``text-rendering`` declarations reduced
  to the one allowlisted ``auto``,
  ``optimizeSpeed``, ``optimizeLegibility``, or
  ``geometricPrecision`` keyword, in canonical
  camelCase however the book cased it (``auto``
  — the explicit reset — and each other setting
  riding as stated over inheritance,
  ``inherit``/``initial``/``unset`` stating
  nothing and keeping the enclosing setting; a
  multiple keyword, a keyword twice, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not read, an unread
  value stating nothing while the words beside
  it still show; the reader re-validates the
  setting and emits only the one fixed
  declaration it names, so a forged marker
  value never reaches the page),
  and ``ruby-position`` declarations reduced
  to the one allowlisted ``under``,
  ``inter-character``, or ``over``/``under``
  plus ``left``/``right`` pair, in canonical
  order however the book ordered or cased them
  (``over`` alone — the initial position, a
  stated ``initial`` stating the same — riding
  unstated as the reset and each other position
  riding as stated over inheritance,
  ``inherit``/``unset`` stating nothing and
  keeping the enclosing position; a multiple
  keyword, a keyword twice, a lone
  ``left``/``right``, ``inter-character``
  beside a side, ``revert``, quoted and
  functional values, and vendor-prefixed
  spellings not read, an unread value stating
  nothing while the words beside it still show;
  the reader re-validates the position and emits
  only the one fixed declaration it names, on
  the run and on the rebuilt ruby group, so a
  forged marker value never reaches the page),
  and ``ruby-align`` declarations reduced
  to the one allowlisted ``start``, ``center``,
  or ``space-between`` keyword, however the
  book cased it (``space-around`` — the
  initial alignment, a stated ``initial``
  stating the same — riding unstated as the
  reset and each other alignment riding as
  stated over inheritance, ``inherit``/
  ``unset`` stating nothing and keeping the
  enclosing alignment, and ``normal`` not a
  ruby alignment; a multiple keyword, a
  keyword twice, ``revert``, quoted and
  functional values, and vendor-prefixed
  spellings not read, an unread value stating
  nothing while the words beside it still
  show; the reader re-validates the alignment
  and emits only the one fixed declaration it
  names, on the run and on the rebuilt ruby
  group, so a forged marker value never
  reaches the page),
  and ``ruby-overhang`` declarations reduced
  to the one allowlisted ``none`` keyword,
  however the book cased it (``auto`` — the
  initial value, a stated ``initial`` stating
  the same — riding unstated as the reset and
  ``none`` riding as stated over inheritance,
  ``inherit``/``unset`` stating nothing and
  keeping the enclosing value, and ``normal``
  not a ruby overhang; a multiple keyword, a
  keyword twice, ``revert``, quoted and
  functional values, and vendor-prefixed
  spellings not read, an unread value stating
  nothing while the words beside it still
  show; the reader re-validates the value and
  emits only the one fixed declaration it
  names, on the run and on the rebuilt ruby
  group, so a forged marker value never
  reaches the page),
  and ``ruby-merge`` declarations reduced
  to the one allowlisted ``separate`` or
  ``collapse`` keyword, however the book
  cased it (``auto`` — the initial value, a
  stated ``initial`` stating the same —
  riding unstated as the reset and
  ``separate``/``collapse`` riding as stated
  over inheritance, ``inherit``/``unset``
  stating nothing and keeping the enclosing
  value, and ``normal``/``none`` not ruby
  merges; a multiple keyword, a keyword
  twice, ``revert``, quoted and functional
  values, escapes, and vendor-prefixed
  spellings not read, an unread value stating
  nothing while the words beside it still
  show; the reader re-validates the value and
  emits only the one fixed declaration it
  names, on the run and on the rebuilt ruby
  group, so a forged marker value never
  reaches the page),
  and ``tab-size`` declarations reduced to
  the one canonical bounded size — a plain
  non-negative number up to 64, or a length
  in px up to 512, em/rem up to 32, or ch up
  to 64 — however the book wrote it (``8`` —
  the initial size, a stated ``normal``/
  ``initial`` stating the same — riding
  unstated as the reset and each other size
  riding as stated over inheritance,
  ``inherit``/``unset`` stating nothing and
  keeping the enclosing size; a negative or
  over-bound size, a size beside another, a
  size twice, ``revert``, quoted and
  functional values, other units, and
  vendor-prefixed spellings not read, an
  unread value stating nothing while the
  words beside it still show; the reader
  re-validates the size and emits only the
  one fixed declaration it names, so a forged
  marker value never reaches the page, and
  the size only affects tab characters the
  words carry),
  and ``caption-side`` declarations reduced to
  the one allowlisted side — ``top`` or
  ``bottom``, the sides the current CSS table
  model states — however the book cased it
  (``top`` — the initial side, a stated
  ``initial`` stating the same — riding
  unstated as the reset and ``bottom`` riding
  as stated over inheritance, ``inherit``/
  ``unset`` stating nothing and keeping the
  enclosing side; the older ``left``/``right``
  sides, a keyword beside another, a keyword
  twice, ``revert``, quoted and functional
  values, and vendor-prefixed spellings not
  read, an unread value stating nothing while
  the words beside it still show; the reader
  re-validates the side and emits only the one
  fixed declaration it names, so a forged
  marker value never reaches the page, and the
  side only places a table caption the book
  states, which this reader rebuilds as a
  paragraph outside the table grid, so the
  carried side does not move it in the current
  layout),
  and ``empty-cells`` declarations reduced to
  the one allowlisted value — ``show`` or
  ``hide``, the values the CSS table model
  states — however the book cased it
  (``show`` — the initial value, a stated
  ``initial`` stating the same — riding
  unstated as the reset and ``hide`` riding
  as stated over inheritance, ``inherit``/
  ``unset`` stating nothing and keeping the
  enclosing value; a keyword beside another,
  a keyword twice, ``revert``, quoted and
  functional values, and vendor-prefixed
  spellings not read, an unread value stating
  nothing while the words beside it still
  show; the reader re-validates the value and
  emits only the one fixed declaration it
  names, so a forged marker value never
  reaches the page, and the value only
  governs empty table cells the book states,
  an empty cell carrying no run of words for
  it to ride on, so the carried value does
  hide any cell's borders or background
  in the current layout),
  and ``border-collapse`` declarations
  reduced to the one allowlisted value —
  ``separate`` or ``collapse``, the values
  the CSS table model states — however the
  book cased it (``separate`` — the initial
  value, a stated ``initial`` stating the
  same — riding unstated as the reset and
  ``collapse`` riding as stated over
  inheritance, ``inherit``/``unset`` stating
  nothing and keeping the enclosing value;
  a keyword beside another, a keyword
  twice, ``revert``, quoted and functional
  values, and vendor-prefixed spellings not
  read, an unread value stating nothing
  while the words beside it still show; the
  reader re-validates the value and emits
  only the one fixed declaration it names,
  so a forged marker value never reaches
  the page, and the value only governs
  table cell borders the book states, this
  reader's own table layout collapsing
  borders by default and the carried value
  riding on the run's span, so a stated
  ``separate`` does not separate the
  table's borders in the current layout),
  and ``table-layout`` declarations reduced
  to the one allowlisted value — ``auto``
  or ``fixed``, the values the CSS table
  model states — however the book cased it
  (``auto`` — the initial value, a stated
  ``initial`` stating the same — riding
  unstated as the reset and ``fixed``
  riding as stated, ``inherit``/``unset``
  stating nothing and keeping the value
  already carried; the property does not
  inherit, so the value rides only inside
  the element stating it, as ``float``
  does; a keyword beside another, a keyword
  twice, ``revert``, quoted and functional
  values, and vendor-prefixed spellings not
  read, an unread value stating nothing
  while the words beside it still show; the
  reader re-validates the value and emits
  only the one fixed declaration it names,
  so a forged marker value never reaches
  the page; this reader rebuilds tables in
  its own grid and the carried value rides
  on the run's span, so a stated ``fixed``
  only governs column sizing where the
  browser applies it to the rebuilt table,
  and does not by itself size that table's
  columns in the current layout),
  and ``border-spacing`` declarations reduced to
  the one canonical bounded length, or a
  horizontal and a vertical one — px up to 512,
  em/rem up to 32, ch up to 64, or a unitless
  ``0``, the stated arity kept even when both
  lengths are equal — however the book cased or
  padded it (``0`` — the initial value, a stated
  ``initial`` stating the same — riding unstated
  as the reset and a stated spacing riding as
  stated over inheritance, ``inherit``/``unset``
  stating nothing and keeping the enclosing
  value; a negative, over-bound, or
  unitless-nonzero length, a percentage, more
  than two lengths, ``revert``, quoted and
  functional values, and vendor-prefixed
  spellings not read, an unread value stating
  nothing while the words beside it still show;
  the reader re-validates the value and emits
  only the one fixed declaration it names, so a
  forged marker value never reaches the page;
  this reader rebuilds tables with
  ``border-collapse: collapse`` by default,
  where spacing has no effect, and the carried
  value rides on the run's span, so it does not
  space the rebuilt table's cells in the current
  layout; no spacing is invented),
  and ``list-style-position`` declarations
  reduced to the one allowlisted keyword
  ``inside`` — the marker flowing with the
  item's text — however the book cased it
  (``outside`` — the initial value, a stated
  ``initial`` stating the same — riding
  unstated as the reset and a stated
  ``inside`` riding as stated over
  inheritance, ``inherit``/``unset`` stating
  nothing and keeping the enclosing value; a
  keyword beside another, a keyword twice,
  ``revert``, quoted and functional values,
  and vendor-prefixed spellings not read, an
  unread value stating nothing while the words
  beside it still show; the ``list-style``
  shorthand is expanded to the type and
  position longhands in declaration order,
  resetting whichever it omits, and a
  shorthand naming an image other than
  ``none`` — a ``url()`` never fetched or
  emitted — or a marker style outside the
  allowlist states nothing at all; the reader
  re-validates the value and emits only the
  one fixed ``list-style-position:inside``
  declaration, so a forged marker value never
  reaches the page; this reader rebuilds lists
  in its own markup and the carried value
  rides on the run's span, so it may not move
  the rebuilt marker in the current layout; no
  marker is invented),
  and ``text-overflow`` declarations
  reduced to the one allowlisted keyword
  ``ellipsis`` — text cut off where it
  overflows its box marked with an
  ellipsis — however the book cased it
  (``clip`` — the initial value, a stated
  ``initial`` stating the same — riding
  unstated as the reset and a stated
  ``ellipsis`` riding as stated,
  ``inherit``/``unset`` stating nothing
  and keeping the value already carried,
  as the property does not inherit; a
  keyword beside another (the two-value
  form included), a keyword twice, a
  quoted string value, ``revert``,
  functional values, and vendor-prefixed
  spellings not read, an unread value
  stating nothing while the words beside
  it still show, and the book's own
  truncation string never emitted; the
  reader re-validates the value and emits
  only the one fixed
  ``text-overflow:ellipsis`` declaration,
  so a forged marker value never reaches
  the page; the value only has visual
  effect when content overflows a
  non-wrapping box, which this reader's
  rebuilt wrapping layout generally does
  not produce, so it may not visibly
  truncate anything; no truncation is
  invented),
  and ``font-size-adjust`` declarations
  reduced to the one canonical bounded
  number from 0 to 2, or ``from-font`` —
  the x-height ratio a fallback font is
  scaled to — however the book cased or
  padded it (``none`` — the initial value,
  a stated ``initial`` stating the same —
  riding unstated as the reset and a
  stated number or ``from-font`` riding
  as stated over inheritance,
  ``inherit``/``unset`` stating nothing
  and keeping the enclosing value; a
  negative or over-bound number, a
  percentage, a unit, an exponent form, a
  metric-named form, a value beside
  another, a value twice, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not read, an
  unread value stating nothing while the
  words beside it still show, and the
  ``font`` shorthand's resetting of the
  value not modelled; the reader
  re-validates the value and emits only
  the one fixed ``font-size-adjust``
  declaration it names, so a forged
  marker value never reaches the page;
  the value only scales a fallback font
  the browser substitutes, so where the
  browser lacks support for it
  (``from-font`` is the newer value) or
  the stated ratio already matches the
  font in use, it changes nothing shown;
  no font is invented or kept),
  and ``text-spacing-trim`` declarations
  reduced to the one allowlisted keyword —
  ``normal``, ``space-all``,
  ``space-first``, ``trim-start``,
  ``trim-both``, or ``trim-all`` — how
  much of the built-in spacing around CJK
  fullwidth punctuation the browser is
  asked to trim, lowercase however the
  book cased it (``normal`` — the initial
  value, a stated ``initial`` stating the
  same — riding as stated as the explicit
  reset over inheritance, ``inherit``/
  ``unset`` stating nothing and keeping
  the enclosing value; a keyword beside
  another, a keyword twice, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not read, an
  unread value stating nothing while the
  words beside it still show, and no
  shorthand read as resetting it; the
  reader re-validates the value and emits
  only the one fixed
  ``text-spacing-trim`` declaration it
  names, so a forged marker value never
  reaches the page; the value only
  governs CJK fullwidth punctuation, so
  elsewhere — and in a browser without
  support for the property — it changes
  nothing shown),
  and ``text-autospace`` declarations
  reduced to ``no-autospace``, or the
  allowlisted tokens
  ``ideograph-alpha``,
  ``ideograph-numeric``, and
  ``punctuation`` in that canonical
  order, each at most once — whether
  the browser puts a small automatic
  space between CJK ideographs and
  neighbouring Latin letters, digits,
  or punctuation, however the book
  ordered or cased them (``normal`` —
  the initial value, a stated
  ``initial`` stating the same —
  riding unstated as the explicit
  reset over inheritance, ``inherit``/
  ``unset`` stating nothing and
  keeping the enclosing value; a token
  twice, ``normal`` or
  ``no-autospace`` beside another
  token, ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not read,
  an unread value stating nothing
  while the words beside it still
  show, and no shorthand read as
  resetting it; the reader
  re-validates the value and emits
  only the one fixed
  ``text-autospace`` declaration it
  names, so a forged marker value
  never reaches the page; the value
  only governs the spacing between CJK
  ideographs and neighbouring Latin
  letters, digits, or punctuation, so
  elsewhere — and in a browser without
  support for the property — it
  changes nothing shown),
  and ``unicode-bidi`` declarations
  reduced to ``embed``, ``isolate``,
  ``bidi-override``,
  ``isolate-override``, or
  ``plaintext`` — how the passage
  takes part in the bidirectional
  ordering of mixed-direction text,
  however the book cased it
  (``normal`` — the initial value, a
  stated ``initial``/``unset``
  stating the same, as the property
  does not inherit — riding unstated
  as the explicit reset over the
  carried value, ``inherit`` stating
  nothing and keeping the carried
  enclosing value; a keyword beside
  another, a keyword twice,
  ``revert``, quoted and functional
  values, and vendor-prefixed
  spellings not read, an unread value
  stating nothing while the words
  beside it still show, and no
  shorthand read as resetting it; the
  reader re-validates the value and
  emits only the one fixed
  ``unicode-bidi`` declaration it
  names, so a forged marker value
  never reaches the page; the value
  only governs the bidirectional
  ordering of mixed-direction text,
  so in single-direction text it
  changes nothing shown, and the
  ``<bdi>``/``<bdo>`` elements are
  still not read),
  and ``image-rendering`` declarations
  reduced to ``auto``, ``smooth``,
  ``high-quality``, ``crisp-edges``,
  or ``pixelated`` — how the browser
  scales the book's images when it
  shows them larger or smaller than
  their own size, however the book
  cased it (``auto`` — the initial
  value, a stated ``initial`` stating
  the same — riding as stated as the
  explicit reset over inheritance,
  ``inherit``/``unset`` stating
  nothing and keeping the enclosing
  value; a keyword beside another, a
  keyword twice, ``revert``, quoted
  and functional values, and
  vendor-prefixed spellings not read,
  an unread value stating nothing
  while the images beside it still
  show, and no shorthand read as
  resetting it; the value is stamped
  on each image inside the passage,
  the image's own stated value
  winning, and the reader
  re-validates it and emits only the
  one fixed ``image-rendering``
  declaration it names, on the run
  and on the image it already
  renders, so a forged marker value
  never reaches the page; the value
  only governs how the browser scales
  images the reader already renders —
  no image is invented or upscaled
  by the reader — so at an image's
  own size, and in a browser without
  support for the property, it
  changes nothing shown),
  and ``object-fit`` declarations
  reduced to ``fill``, ``contain``,
  ``cover``, ``none``, or
  ``scale-down`` — how the browser
  fits the book's images into their
  box, however the book cased it
  (``fill`` — the initial value, a
  stated ``initial`` stating the same
  — riding as stated as the explicit
  reset over a carried value, though
  the property does not inherit and
  the carried value rides only inside
  the element stating it,
  ``inherit``/``unset`` stating
  nothing and keeping the enclosing
  value; a keyword beside another, a
  keyword twice, ``revert``, quoted
  and functional values, and
  vendor-prefixed spellings not read,
  an unread value stating nothing
  while the images beside it still
  show, and no shorthand read as
  resetting it; the value is stamped
  on each image inside the passage,
  the image's own stated value
  winning, and the reader
  re-validates it and emits only the
  one fixed ``object-fit``
  declaration it names, on the run
  and on the image it already
  renders, so a forged marker value
  never reaches the page; the value
  only governs how the browser fits
  images the reader already renders
  into their box — no image is
  invented or cropped by the reader —
  so where the box follows the
  image's own size and shape, and in
  a browser without support for the
  property, it changes nothing shown),
  and ``object-position`` declarations
  reduced to their canonical form — one
  or two tokens, each
  ``left``/``center``/``right``/``top``/``bottom``
  or a percentage from ``0%`` to
  ``100%`` with bounded decimals — where
  inside its box the browser places the
  book's images, however the book cased
  or ordered them (``50% 50%`` — the
  initial value, a stated ``initial``
  stating the same — riding as stated as
  the explicit reset over a carried
  value, though the property does not
  inherit and the carried value rides
  only inside the element stating it,
  ``inherit``/``unset`` stating nothing
  and keeping the enclosing value;
  lengths, the three- and four-token
  offset forms, a keyword twice or
  beside its opposite on the same axis,
  ``revert``, quoted and functional
  values, and vendor-prefixed spellings
  not read, an unread value stating
  nothing while the images beside it
  still show, and no shorthand read as
  resetting it; the value is stamped on
  each image inside the passage, the
  image's own stated value winning, and
  the reader re-validates it and emits
  only the one fixed ``object-position``
  declaration it names, on the run and
  on the image it already renders, so a
  forged marker value never reaches the
  page; the value only governs where the
  browser places images the reader
  already renders inside their box — it
  matters when ``object-fit`` crops or
  letterboxes, and no image is invented
  or cropped by the reader — so at an
  image's natural size, where the box
  follows the image's own size and
  shape, and in a browser without
  support for the property, it may
  change nothing shown),
  and ``aspect-ratio`` declarations
  reduced to their canonical form —
  ``auto``, a bounded ratio such as
  ``4 / 3`` (each side a positive
  number no more than 10000 with
  bounded decimals, padding dropped,
  a whole-number ratio reduced to
  its simplest terms, and the
  quotient itself between 1/100 and
  100), or ``auto`` beside that
  ratio, written ``auto`` first —
  the shape the browser gives the
  box of the book's images and
  containers, however the book cased
  or ordered them (``auto`` — the
  initial value, a stated
  ``initial`` stating the same —
  riding as stated as the explicit
  reset over a carried value, though
  the property does not inherit and
  the carried value rides only inside
  the element stating it,
  ``inherit``/``unset`` stating
  nothing and keeping the enclosing
  value; a ratio stated twice,
  ``auto`` twice or beside anything
  but one ratio, a zero, negative,
  or out-of-bounds side or quotient,
  ``revert``, quoted and functional
  values, and vendor-prefixed
  spellings not read, an unread
  value stating nothing while the
  images beside it still show, and
  no shorthand read as resetting it;
  the value is stamped on each image
  inside the passage, the image's
  own stated value winning, and the
  reader re-validates it and emits
  only the one fixed
  ``aspect-ratio`` declaration it
  names, on the run and on the image
  it already renders, so a forged
  marker value never reaches the
  page; the value only governs the
  shape of the box of images and
  passages the reader already
  renders — no image is invented or
  resized by the reader, and the
  container box itself is not
  recreated — so where the box
  follows the image's own size and
  shape, and in a browser without
  support for the property, it may
  change nothing shown),
  and ``image-orientation``
  declarations reduced to one
  allowlisted keyword — ``none`` or
  ``from-image``, lowercase however
  the book cased it — whether the
  browser applies the EXIF
  orientation metadata of the
  book's images when it shows them
  (``from-image`` — the initial
  value, a stated ``initial``
  stating the same — riding as
  stated as the explicit reset over
  a carried value, though the
  property does not inherit and the
  carried value rides only inside
  the element stating it,
  ``inherit``/``unset`` stating
  nothing and keeping the enclosing
  value; the deprecated angle and
  flip forms, a keyword beside
  another, a keyword twice,
  ``revert``, quoted and functional
  values, and vendor-prefixed
  spellings not read, an unread
  value stating nothing while the
  images beside it still show, and
  no shorthand read as resetting it;
  the value is stamped on each image
  inside the passage, the image's
  own stated value winning, and the
  reader re-validates it and emits
  only the one fixed
  ``image-orientation`` declaration
  it names, on the run and on the
  image it already renders, so a
  forged marker value never reaches
  the page; the value only governs
  whether the browser applies EXIF
  orientation to images the reader
  already renders — no image is
  invented or rotated by the
  reader — so an image without EXIF
  orientation metadata, and a
  browser without support for the
  property, is unaffected),
  and ``box-sizing`` declarations
  reduced to one allowlisted
  keyword — ``content-box`` or
  ``border-box``, lowercase however
  the book cased it — whether a
  stated width or height covers the
  content alone or the padding and
  border too, the
  universal-selector reset many
  books state for every box
  (``content-box`` — the initial
  value, a stated ``initial``
  stating the same — riding as
  stated as the explicit reset over
  a carried value, though the
  property does not inherit and the
  carried value rides only inside
  the element stating it,
  ``inherit``/``unset`` stating
  nothing and keeping the enclosing
  value; a keyword beside another,
  a keyword twice, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not
  read, an unread value stating
  nothing while the images beside
  it still show, and no shorthand
  read as resetting it; the value
  is stamped on each image inside
  the passage, the image's own
  stated value winning, and the
  reader re-validates it and emits
  only the one fixed ``box-sizing``
  declaration it names, on the run
  and on the image it already
  renders, so a forged marker value
  never reaches the page; the value
  only governs how a stated width
  or height is counted for boxes
  the reader already renders with
  width, border, or padding — no
  box, width, border, or padding is
  invented by the reader, and the
  container box itself is not
  recreated — so where a box states
  no width or height, or has no
  padding or border to count, and
  in a browser without support for
  the property, it may change
  nothing shown),
  and ``text-size-adjust``
  declarations reduced to
  ``none``, ``auto``, or one
  canonical bounded percentage
  from 0% to 1000%, a leading
  ``+``/zeros and trailing
  fraction zeros stripped — how
  much the book asks a mobile
  browser to inflate its text when
  it autosizes it for a small
  screen (``auto`` — the initial
  value, a stated ``initial``
  stating the same — riding as
  stated as the explicit reset
  over a carried value, as the
  property inherits,
  ``inherit``/``unset`` stating
  nothing and keeping the
  enclosing value; a negative or
  over-bound percentage, a unit
  other than ``%``, a bare number,
  an exponent form, a value beside
  another, a value twice,
  ``revert``, quoted and
  functional values, and
  vendor-prefixed spellings not
  read, an unread value stating
  nothing while the words beside
  it still show, and no shorthand
  read as resetting it; the reader
  re-validates it and emits only
  the one fixed unprefixed
  ``text-size-adjust``
  declaration it names, so a
  forged marker value never
  reaches the page; the value only
  governs mobile text autosizing
  — no size is invented by the
  reader — so on a desktop
  browser, which may ignore the
  property, and where no
  autosizing happens, it changes
  nothing shown),
  and ``quotes`` declarations
  reduced to ``none``, ``auto``,
  or one to four pairs of marks,
  each one or two characters from
  a fixed set of quotation
  characters, carried in
  canonical form as the marks
  joined by ``|`` — the quotation
  marks a ``<q>`` shows, outer
  pair first, then the nested
  pairs (``auto`` — the initial
  value, a stated ``initial``
  stating the same — riding as
  stated as the explicit reset
  over a carried value, as the
  property inherits,
  ``inherit``/``unset`` stating
  nothing and keeping the
  enclosing value; a mark outside
  the fixed set, an empty or
  longer string, an odd count or
  a fifth pair, an unquoted mark,
  a keyword beside the marks,
  ``revert``, functional values,
  escapes, and vendor-prefixed
  spellings not read, an unread
  value stating nothing while the
  words beside it still show, and
  no shorthand read as resetting
  it; the reader re-validates it
  and emits only the one fixed
  ``quotes`` declaration the
  canonical marks name, rebuilt
  from the marks alone, so a
  forged marker value — the
  book's quoted CSS text
  included — never reaches the
  page; the value only governs
  the marks a ``<q>`` shows —
  marks typed into the text
  itself are the text, and no
  mark is invented by the reader
  — so where a passage holds no
  ``<q>``, it changes nothing
  shown),
  and ``forced-color-adjust``
  declarations reduced to the one
  allowlisted keyword ``auto`` or
  ``none``, lowercase however the
  book cased it — whether the
  browser may repaint a passage in
  the reader's forced colours or
  the book asks to keep its own
  colours there (``auto`` — the
  initial value, a stated
  ``initial`` stating the same —
  riding as stated as the explicit
  reset over a carried value, as
  the property inherits,
  ``inherit``/``unset`` stating
  nothing and keeping the
  enclosing value; the newer
  ``preserve-parent-color``
  keyword, a keyword beside
  another or twice, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not
  read, an unread value stating
  nothing while the words beside
  it still show, and no shorthand
  read as resetting it; the reader
  re-validates it and emits only
  the one fixed
  ``forced-color-adjust``
  declaration the keyword names, so
  a forged marker value never
  reaches the page; the value only
  governs repainting in a forced-
  colours mode — no colour is
  invented by the reader beyond
  what the passage already states
  — so where no forced-colours
  mode is active, and in a browser
  without support for the
  property, it changes nothing
  shown),
  and ``print-color-adjust``
  declarations reduced to the one
  allowlisted keyword ``auto``,
  ``economy``, or ``exact``,
  lowercase however the book cased
  it — whether the browser may
  adjust a passage's colors when
  printing or exporting to PDF to
  save ink, or the book asks for
  them exactly as stated there
  (``auto`` — the initial value, a
  stated ``initial``/``unset``
  stating the same, as the
  property does not inherit —
  riding as stated as the explicit
  reset over a carried value,
  ``inherit`` stating nothing and
  keeping the enclosing value; a
  keyword beside another or twice,
  ``revert``, quoted and functional
  values, and vendor-prefixed
  spellings not read, an unread
  value stating nothing while the
  words beside it still show, and
  no shorthand read as resetting
  it; the reader re-validates it
  and emits only the one fixed
  ``print-color-adjust``
  declaration the keyword names, so
  a forged marker value never
  reaches the page; the value only
  governs color adjustment when
  printing or exporting to PDF —
  no color is invented by the
  reader beyond what the passage
  already states, and the reader's
  own print rules still force black
  text on a transparent background,
  which ``exact`` does not undo —
  so on screen, and in a browser
  without support for the property,
  it changes nothing shown),
  and ``accent-color`` declarations
  reduced to ``auto`` or one
  allowlisted colour, an allowlisted
  named colour, ``currentcolor``, or
  lowercase ``#rrggbb``, the same
  bounded subset the text and
  decoration colours are read in,
  lowercase however the book cased it
  — the colour the book states for the
  form controls inside a passage
  (``auto`` — the initial value, a
  stated ``initial`` stating the same
  — riding as stated as the explicit
  reset over a carried colour,
  ``inherit``/``unset`` stating
  nothing and keeping the enclosing
  value, as the property inherits; a
  colour beside another word or twice,
  ``transparent``, ``revert``, quoted
  and functional values, alpha hex
  forms, system colours, and
  vendor-prefixed spellings not read,
  an unread value stating nothing
  while the words beside it still
  show, and no shorthand read as
  resetting it; the reader
  re-validates it and emits only the
  one fixed ``accent-color``
  declaration the value names, so a
  forged marker value never reaches
  the page; the value only colours
  form controls and progress bars
  rendered inside the passage — no
  colour is invented by the reader
  beyond what the book states, and the
  reader's own controls outside the
  passage are unaffected — so where
  the passage holds no such control,
  and in a browser without support for
  the property, it changes nothing
  shown),
  and ``color-scheme`` declarations
  reduced to one allowlisted value,
  ``normal``, ``light``, ``dark``,
  ``light dark``, ``dark light``, ``only
  light``, or ``only dark``, lowercase
  however the book cased it, the words
  joined by one space however the book
  spaced them — which colour scheme the
  book states a passage is designed for
  (``normal`` — the initial value, a
  stated ``initial`` stating the same —
  riding as stated as the explicit reset
  over a carried scheme,
  ``inherit``/``unset`` stating nothing
  and keeping the enclosing value, as
  the property inherits; a custom scheme
  name, ``only`` alone or beside both
  schemes, a scheme twice, ``normal``
  beside another word, ``revert``,
  quoted and functional values, and
  vendor-prefixed spellings not read, an
  unread value stating nothing while the
  words beside it still show, and no
  shorthand read as resetting it; the
  reader re-validates it and emits only
  the one fixed ``color-scheme``
  declaration the value names, so a
  forged marker value never reaches the
  page; the value only tells the browser
  which scheme to draw the browser-drawn
  parts inside the passage in — form
  controls and system colours — it does
  not itself recolour the book's text or
  background, no scheme is invented by
  the reader beyond what the book
  states, and the reader's own controls
  and theme outside the passage are
  unaffected — so where the passage
  holds no such part, and in a browser
  without support for the property, it
  changes nothing shown),
  and ``caret-color`` declarations
  reduced to ``auto`` or one
  allowlisted colour, an allowlisted
  named colour, ``currentcolor``, or
  lowercase ``#rrggbb``, the same
  bounded subset the text and
  decoration colours are read in,
  lowercase however the book cased it
  — the colour the book states for the
  text cursor inside a passage
  (``auto`` — the initial value, a
  stated ``initial`` stating the same
  — riding as stated as the explicit
  reset over a carried colour,
  ``inherit``/``unset`` stating
  nothing and keeping the enclosing
  value, as the property inherits; a
  colour beside another word or twice,
  ``transparent``, ``revert``, quoted
  and functional values, alpha hex
  forms, system colours, and
  vendor-prefixed spellings not read,
  an unread value stating nothing
  while the words beside it still
  show, and no shorthand read as
  resetting it; the reader
  re-validates it and emits only the
  one fixed ``caret-color``
  declaration the value names, so a
  forged marker value never reaches
  the page; the value only colours
  the text cursor in editable fields
  rendered inside the passage — no
  colour is invented by the reader
  beyond what the book states, and the
  reader's own fields outside the
  passage are unaffected — so where
  the passage holds no editable field,
  and in a browser without support for
  the property, it changes nothing
  shown),
  and ``width``/``max-width``/``min-width``
  declarations reduced to one bounded canonical
  length each — lengths converted approximately to
  em and clamped, a width or maximum to 8–60em or
  15–100% of the reader's
  column, a minimum to 0–32em or 0–100% — so a
  hostile book cannot squeeze a block to a sliver,
  widen it past the reader's widest column, or force
  horizontal overflow (the reader further caps a
  width or minimum at the column it sits in,
  ``min(<value>,100%)``, and re-validates the values
  with the shared normalizers before emitting the one
  declaration each names, so a forged block value
  never reaches the page as CSS text; negative,
  unitless, viewport-unit, intrinsic-keyword, and
  functional values — ``calc()``, ``var()``,
  ``url()`` — state nothing and fetch nothing; the
  logical ``inline-size`` spellings are read only as
  this same bounded width in horizontal writing (as
  the bounded height in vertical writing), cascading
  with the physical name and never kept as CSS text,
  and a value on an
  inline element, an image, a scene break, or inside
  a table is not read; none of them inherits, a
  container's measure stamping each text block
  inside it combined with the block's own, so no
  stated width can hide, move, or resize anything
  outside the block that carries it),
  and ``height``/``max-height``/``min-height``
  declarations reduced to one bounded canonical
  length each — lengths converted approximately to
  em and clamped, an exact height to 2–40em or
  10–100%, a maximum to 6–80em or 15–100%, a minimum
  to 0–24em or 0–100% — so a hostile book cannot
  squeeze a block to a sliver or force a screenful of
  blank space (the reader shows a stated exact height
  only as a floor the block may grow past, caps either
  floor at 60% of the viewport height, caps a stated
  maximum at 80% of the viewport height with scrolling
  inside the panel so words are neither clipped nor
  spilled, and re-validates the values with the shared
  normalizers before emitting the declarations they
  name, so a forged block value never reaches the page
  as CSS text; negative, unitless, viewport-unit,
  intrinsic-keyword, and functional values —
  ``calc()``, ``var()``, ``url()`` — state nothing and
  fetch nothing; the logical ``block-size`` spellings
  are read only as this same bounded height in
  horizontal writing (as the bounded width in
  vertical writing), the same way, and a value on an
  inline element, an image, a scene
  break, or inside a table is not read; none of them
  inherits, a container's constraint stamping each
  text block inside it combined with the block's own,
  so no stated height can hide, move, or resize
  anything outside the block that carries it),
  and ``letter-spacing``/
  ``word-spacing`` declarations reduced to one fixed
  spacing/gap each (the stated length never kept), and
  relative ``font-size`` declarations reduced to one fixed
  step up/down each (the stated size never kept; absolute
  lengths are not read), and ``font-family`` declarations
  reduced to monospace or not by the first generic family
  alone (no named font is kept, so no font name reaches the
  page), and ``font-stretch`` declarations reduced to
  condensed or expanded (the stated keyword step or
  percentage never kept), and ``hyphens`` declarations
  reduced to auto or none (``manual`` switching an
  inherited hyphenation off; unknown and vendor-prefixed
  values not read), and ``overflow-wrap``/``word-wrap``/
  ``word-break`` declarations reduced to the allowlisted
  breaking words (``normal`` switching an inherited
  breaking off, the deprecated ``word-break: break-word``
  read only as ``word-break: normal`` with
  ``overflow-wrap: anywhere``; unknown, expression, and
  vendor-prefixed values not read, so a book cannot
  smuggle a declaration through a breaking token, and
  the reader emits only the one fixed declaration each
  word names), and ``writing-mode`` declarations
  reduced to vertical-rl, vertical-lr, or
  horizontal-tb (the last switching an inherited
  vertical mode off; ``sideways-rl``/``sideways-lr``,
  unknown, and vendor-prefixed values not read; the
  reader emits only the one fixed declaration each
  mode names, a vertical showing bounded in height
  with sideways scrolling, so a book cannot make the
  reader page taller or wider than its column), and
  ``text-orientation`` declarations reduced to
  upright, mixed, or sideways (``mixed`` switching an
  inherited upright/sideways setting off;
  ``sideways-right`` read as sideways;
  ``sideways-left``, unknown, and vendor-prefixed
  values not read; the reader emits only the one
  fixed declaration each value names), and
  ``text-combine-upright`` declarations reduced to
  all, none, or digits 2/3/4 (``none`` switching an
  enclosing combined passage off; ``digits`` with a
  count outside 2-4 or no count, unknown values, and
  the vendor-prefixed ``-webkit-text-combine``/
  ``-epub-text-combine`` spellings not read; the
  reader emits only the one fixed declaration each
  value names), and a stated
  ``lang``/``xml:lang``
  reduced to one short normalized tag (free-text,
  hostile, quote-bearing, or overlong values state
  nothing; the reader re-validates the tag before
  emitting it as a ``lang`` attribute on the block,
  cell, or run, so no attribute text from the book can
  ride into the page — the tag remains the book's
  unverified claim about its words), and ``float``
  declarations reduced to which side
  the words sit at (only the side is read, the stated width
  and margins never kept, so a book cannot push words off
  the column; the logical values and a float inside a table
  are not read), and ``clear`` declarations reduced to
  which side the block starts below floats on (only the
  allowlisted ``left``/``right``/``both`` word is kept, so
  no CSS text reaches the page; the logical values and a
  clear inside a table are not read, and an empty cleared
  spacer lends its clear to the next text block instead of
  standing as an empty paragraph a hostile chapter could
  flood the flow with), and ``break-before``/
  ``break-after`` declarations (the legacy
  ``page-break-*`` aliases included) reduced to one bit
  on the first text block after the break (only whether a
  fresh page is stated is kept, so no CSS text reaches
  the page and a hostile chapter cannot flood the flow
  with empty spacer paragraphs; the column/region values
  and a break inside a table are not read), and
  ``break-inside`` declarations (the legacy
  ``page-break-inside`` alias included) reduced to the
  one allowlisted ``avoid``/``avoid-page``/
  ``avoid-column`` word on the block, row, cell, or
  group, so no CSS text reaches the page and a book
  cannot smuggle layout through it; ``avoid-region``
  and a value on an inline element or inside a cell
  are not read), and ``orphans``/``widows``
  declarations reduced to one allowlisted count from
  1 to 10 on the block, row, cell, or group (the
  initial value 2 stamps nothing, so a stated
  ``2``/``initial`` only resets an inherited count;
  zero, a negative, fractional, huge, or non-integer
  count states nothing, so a book cannot strand a
  block whole behind an unbounded count or smuggle a
  declaration through a count token, and a value on
  an inline element or inside a cell is not read; the
  reader re-checks each count and emits only the
  fixed declaration it names), and
  ``text-align-last`` declarations reduced to one
  allowlisted alignment word on the block, row,
  cell, or group (the initial ``auto`` stamps
  nothing, so a stated ``auto``/``initial`` only
  resets an inherited value; ``match-parent``,
  unknown, expression, and vendor-prefixed values
  state nothing, so a book cannot smuggle a
  declaration through a last-line token, and a value
  on an inline element or inside a cell is not read;
  the reader re-checks the word and emits only the
  fixed declaration it names), and
  ``column-count``/``column-width``/
  ``columns``/``column-rule``/``column-gap``/``gap``/
  ``column-span``/``column-fill`` declarations reduced to
  one allowlisted multi-column kind (a count of 2-4, a
  stated 5-12 clamped to 4, a width bucketed to a fixed
  em step, a stated rule between the columns kept only
  as a style at a bucketed ``thin``/``medium``/``thick``
  width, a stated gap bucketed to a fixed em step and
  clamped, a stated span kept only as ``all``/``none``,
  a stated fill kept only as
  ``balance``/``auto``/``balance-all``;
  the stated lengths and the stated rule color
  never kept — only whether the color would show — so a
  book cannot squeeze words into hairline columns, push
  them apart with an unbounded gap, or
  smuggle a declaration through a width, gap, span, fill, or
  color token,
  and the reader draws a kept rule in its own text
  color; huge, negative,
  fractional, percentage, expression, url, and
  vendor-prefixed values and a value on an inline
  element, a row or row group, inside a cell, or on
  the chapter's html/body are not read, and neither
  is a span stated on a cell; the reader re-checks
  the kind and emits
  only the fixed declarations it names, with the
  bucketed gap, a least column width, and a kept rule
  only where the columns themselves show, a ``span``
  block carrying no declarations and reading at the
  full width), and
  ``line-height``
  declarations
  reduced to one fixed tight/loose leading each (the stated
  value never kept; absolute lengths are not read), and
  margin/padding declarations reduced to which inline sides
  are inset (only whether each side's stated length is
  positive is read, the length itself never kept, so a book
  cannot push words off the column or smuggle a declaration
  through a shorthand component) and to one bounded
  canonical vertical spacing per side (``margin-top``/
  ``margin-bottom`` clamped to 0–6em or 0–20%,
  ``padding-top``/``padding-bottom`` to 0–4em or 0–15%,
  the logical block spellings and the ``margin``/
  ``padding``/``margin-block``/``padding-block``
  shorthands expanded in declaration order; the reader
  re-validates each side with the shared normalizers
  before emitting it, so a book cannot push a block a
  screenful away, pull it over its neighbour with a
  negative margin, or smuggle a declaration through a
  spacing token; a container's spacing stamps only its
  first/last text block, combined capped, and
  functional, viewport-unit, and unitless values state
  nothing and fetch nothing), and
  ``background``/``background-color`` declarations reduced
  to whether a wash that would show is stated (only that
  one bit is read, the stated color never kept, so a book
  cannot recolor the reader's page or smuggle a declaration
  through a color token; an image background is not read
  and nothing is fetched for it), and
  ``border`` declarations reduced to whether a rule that
  would show is stated (only that one bit is read, the
  stated width, style, color, and side never kept, so a
  book cannot frame the reader's page or smuggle a
  declaration through a border token; border images
  are not read and nothing is fetched for them), and
  ``border-radius`` declarations reduced to one bounded
  canonical radius (each corner clamped to 0–3em or
  0–50% per axis, the shorthand and the physical and
  logical corner longhands expanded in declaration
  order, a logical name resolving only to which
  physical corner its bounded pair rounds under the
  element's writing mode and direction; the reader
  re-validates the value with the shared normalizer
  before emitting it, so a book cannot round a block
  into a pill that swallows its words or smuggle a
  declaration through a radius token; a container's
  radius stamps each block inside it combined by the
  rounder corner, and negative, unitless, functional,
  and viewport-unit values state nothing and fetch
  nothing), and
  ``box-shadow`` declarations reduced to one bounded
  canonical shadow list (one to three shadows, each
  length clamped to its bound in em and the colour
  to the bounded named/``currentcolor``/
  ``transparent``/``#rrggbb`` forms; the reader
  re-validates the value with the shared normalizer
  before emitting it, so a book cannot throw a
  shadow across the reader's column or smuggle a
  declaration through a shadow token; a container's
  shadow stamps each block inside it with the
  nearest stated shadow winning whole, and a
  negative blur, unitless, percentage, functional,
  and viewport-unit values state nothing and fetch
  nothing), and
  ``outline`` declarations reduced to one bounded
  canonical ring (the width a keyword or a length
  clamped to 0–0.5em, the style allowlisted, the
  colour in the bounded named/``currentcolor``/
  ``transparent``/``#rrggbb`` forms, the offset
  clamped to ±1em; the reader re-validates both
  values with the shared normalizers before emitting
  them, so a book cannot ring a block across the
  reader's column or smuggle a declaration through
  an outline token; a container's outline stamps
  each block inside it with the nearest stated
  visible outline winning whole, and negative,
  unitless, percentage, functional, ``auto``/
  ``invert``, and viewport-unit values state nothing
  and fetch nothing), and
  ``text-shadow`` declarations reduced to one bounded
  canonical shadow list (one to three shadows, each
  length clamped to its bound in em and the colour
  to the bounded named/``currentcolor``/
  ``transparent``/``#rrggbb`` forms, no spread or
  ``inset``; the reader re-validates the value with
  the shared normalizer before emitting it, so a
  book cannot throw a shadow across the reader's
  column or smuggle a declaration through a shadow
  token; a container's shadow stamps each block
  inside it with the nearest stated shadow winning
  whole, and a negative blur, unitless, percentage,
  functional, and viewport-unit values state
  nothing and fetch nothing; printing resets it),
  and
  ``filter`` declarations reduced to one bounded
  canonical function list (one to three functions,
  each amount clamped to its bound and re-emitted
  canonically, no ``drop-shadow()`` and no
  ``url()``; the reader re-validates the value
  with the shared normalizer before emitting it,
  so a book cannot blur or blow out the reader's
  column, make the reader fetch a filter
  definition, or smuggle a declaration through a
  filter token; a container's filter stamps each
  block inside it with the nearest stated filter
  winning whole, and a negative, unitless-blur,
  functional, and viewport-unit value states
  nothing and fetches nothing; printing resets
  it), and
  ``transform`` declarations reduced to one bounded
  canonical function list (one to three flat
  functions, each amount clamped to its bound and
  re-emitted canonically, no ``matrix()``, no
  three-dimensional function, and no ``url()``; the
  reader re-validates the value with the shared
  normalizer before emitting it, so a book cannot
  swing, blow up, or throw the reader's column,
  make the reader fetch a transform definition, or
  smuggle a declaration through a transform token;
  a container's transform stamps each block inside
  it with the nearest stated transform winning
  whole, and a non-degree, percentage, unitless,
  functional, and viewport-unit value states
  nothing and fetches nothing; printing resets
  it), and
  ``mix-blend-mode`` declarations reduced to one canonical
  keyword from the fifteen blending keywords (no
  ``url()``, ``var()``, or ``calc()``; the reader
  re-validates the keyword with the shared normalizer
  before emitting it, so a book cannot make the reader
  fetch a blend definition or smuggle a declaration
  through a blend token; a container's blend mode stamps
  each block inside it with the nearest stated blend mode
  winning whole, and ``none``, the newer compositing
  keywords, and any other value state nothing and fetch
  nothing; printing resets it), and
  ``background-blend-mode`` declarations reduced to one
  canonical comma-separated list of one to three keywords
  (the fifteen blending keywords, with ``normal`` allowed
  per layer; no ``url()``, ``var()``, or ``calc()``; the
  reader re-validates the list with the shared normalizer
  before emitting it, so a book cannot make the reader
  fetch a blend definition or smuggle a declaration
  through a blend token; a container's background blend
  mode stamps each block inside it with the nearest stated
  list winning whole, and ``none``, the newer compositing
  keywords, an empty layer, a fourth layer, and any other
  value state nothing and fetch nothing, one invalid layer
  invalidating the whole declaration; printing resets it),
  and
  ``isolation`` declarations reduced to the one canonical
  keyword ``isolate`` (no ``url()``, ``var()``, or
  ``calc()``; the reader re-validates the keyword with the
  shared normalizer before emitting it, so a book cannot
  make the reader fetch a group definition or smuggle a
  declaration through an isolation token; a container's
  isolation stamps each block inside it with the nearest
  stated isolation winning whole, and ``none`` and any
  other value state nothing and fetch nothing; printing
  resets it), and
  ``overflow`` declarations and their
  ``overflow-x``/``overflow-y`` longhands reduced to one
  canonical keyword, or two — the horizontal and vertical
  keywords, the shorthand and the longhands cascading as
  one property family, each axis on its own (no ``url()``,
  ``var()``, or ``calc()``; the reader
  re-validates the keywords with the shared normalizer
  before emitting them, so a book cannot make the reader
  fetch an overflow definition or smuggle a declaration
  through an overflow token; a container's overflow
  stamps each block inside it with the nearest stated
  overflow winning whole, and ``none``, more than two
  keywords in the shorthand, more than one in a longhand,
  and any other value state nothing and fetch nothing; a
  stated ``hidden`` or ``clip`` can hide text visually
  where the box bounds it, but the words stay in the page
  and in search, as with the opacity and visibility
  already carried, and printing resets it), and
  ``scroll-behavior`` declarations reduced to the one
  canonical keyword ``smooth`` (no ``url()``, ``var()``,
  or ``calc()``; the reader re-validates the keyword
  with the shared normalizer before emitting it, so a
  book cannot make the reader fetch a scroll definition
  or smuggle a declaration through a scroll-behaviour
  token; a container's scroll behaviour stamps each
  block inside it with the nearest stated scroll
  behaviour winning whole, and ``none`` and any other
  value state nothing and fetch nothing; the glide only
  shows where the block is a scroll container, a
  reader's reduced-motion preference stays the browser's
  and the user's setting, not modeled or overridden, and
  printing resets it), and
  ``overscroll-behavior`` declarations (with the
  ``overscroll-behavior-x``/``overscroll-behavior-y``
  longhands) reduced to the canonical keyword or pair,
  each axis ``auto``, ``contain``, or ``none`` (no
  ``url()``, ``var()``, or ``calc()``; the reader
  re-validates the keywords with the shared normalizer
  before emitting them, so a book cannot make the reader
  fetch an overscroll definition or smuggle a declaration
  through an overscroll-behaviour token; a container's
  overscroll behaviour stamps each block inside it with
  the nearest stated overscroll behaviour winning whole,
  and ``smooth``, more than two keywords in the shorthand,
  more than one in a longhand, and any other value state
  nothing and fetch nothing; the containment only shows
  where the block is a scroll container, and printing
  resets it),
  ``scroll-snap-type`` declarations reduced to the
  canonical axis-and-strictness pair, ``x``, ``y``,
  ``both``, ``block``, or ``inline`` with
  ``mandatory`` or ``proximity`` always beside it
  (no ``url()``, ``var()``, or ``calc()``; the reader
  re-validates the keywords with the shared
  normalizer before emitting them, so a book cannot
  make the reader fetch a snap definition or smuggle
  a declaration through a scroll-snap-type token; a
  container's scroll snap type stamps each block
  inside it with the nearest stated scroll snap type
  winning whole, and a strictness alone, an axis
  twice, ``none`` beside a strictness, more than two
  keywords, and any other value state nothing and
  fetch nothing; the snap positions of its
  contents are read beside it as
  ``scroll-snap-align`` declarations reduced to
  the canonical keyword or keyword pair,
  ``start``, ``end``, or ``center`` once or
  twice, ``none`` allowed beside a stated
  alignment (no ``url()``, ``var()``, or
  ``calc()``; the reader re-validates the
  keywords with the shared normalizer before
  emitting them, so a book cannot make the
  reader fetch an alignment definition or
  smuggle a declaration through a
  scroll-snap-align token; a container's
  alignment stamps each block inside it with the
  nearest stated alignment winning whole, and
  more than two keywords and any other value
  state nothing and fetch nothing; the alignment
  only shows where the block sits inside a
  scroll container that states a scroll snap
  type, and printing resets it; the mandatory
  stops of its contents are read beside it as
  ``scroll-snap-stop`` declarations reduced to
  the canonical keyword ``always`` (no
  ``url()``, ``var()``, or ``calc()``; the reader
  re-validates the keyword with the shared
  normalizer before emitting it, so a book cannot
  make the reader fetch a stop definition or
  smuggle a declaration through a
  scroll-snap-stop token; a container's stop
  stamps each block inside it with the nearest
  stated stop winning whole, and ``none``, more
  than one keyword, and any other value state
  nothing and fetch nothing; the stop only shows
  where the block sits inside a scroll container
  that states a scroll snap type and the block
  states a scroll snap alignment, and printing
  resets it; the clear space its contents ask
  to keep when scrolled or snapped into view is
  read beside it as ``scroll-margin`` and
  ``scroll-margin-top`` and kin longhand
  declarations, each side cascading on its
  own, reduced to one to four bounded
  canonical lengths in em, each clamped to
  0–6em (no percentage component, ``url()``,
  ``var()``, or ``calc()``; the reader
  re-validates the shorthand with the shared
  normalizer before emitting it, so a book
  cannot make the reader fetch a margin
  definition or smuggle a declaration through a
  scroll-margin token; a container's margin
  stamps each block inside it with the nearest
  stated margin winning whole, and ``auto``,
  ``none``, more than four components, more
  than one component in a longhand, and any
  other value state nothing and fetch nothing;
  the margin
  only shows where the block is scrolled or
  snapped into view, and printing
  resets it; the clear space a scroll
  container asks to keep inside its own edges
  when its contents are scrolled or snapped
  into view is read beside it as
  ``scroll-padding`` and
  ``scroll-padding-top`` and kin longhand
  declarations, each side cascading on its
  own, reduced to
  one to four bounded canonical components —
  lengths in em each clamped to 0–6em,
  percentages each clamped to 0–100%, an
  ``auto`` side beside stated sides collapsing
  to zero (no ``url()``, ``var()``, or
  ``calc()``; the reader re-validates the
  shorthand with the shared normalizer before
  emitting it, so a book cannot make the reader
  fetch a padding definition or smuggle a
  declaration through a scroll-padding token; a
  container's padding stamps each block inside
  it with the nearest stated padding winning
  whole, and ``none``, more than four
  components in the shorthand, more than one
  in a longhand, and any other value state
  nothing and fetch nothing; the padding only
  shows where the block
  is itself a scroll container and its contents
  are scrolled or snapped into view, and
  printing resets it); the scrollbar width a scroll
  container asks for is read beside it as
  ``scrollbar-width`` declarations reduced to
  the canonical keyword ``thin`` or ``none``
  (no length, ``url()``, ``var()``, or
  ``calc()``; the reader re-validates the
  keyword with the shared normalizer before
  emitting it, so a book cannot make the
  reader fetch a width definition or smuggle
  a declaration through a scrollbar-width
  token; a container's width stamps each
  block inside it with the nearest stated
  width winning whole, and a length, more
  than one keyword, and any other value
  state nothing and fetch nothing; the width
  only shows where the block is itself a
  scroll container, so ``none`` can hide a
  bar there but never the words, and
  printing resets it); the scrollbar
  colours a scroll container asks for are
  read beside the width as
  ``scrollbar-color`` declarations reduced
  to two canonical colours (thumb then
  track: allowlisted named, ``transparent``,
  ``currentcolor``, or lowercase
  ``#rrggbb``; no functional/system colour,
  alpha hex, ``url()``, ``var()``, or
  ``calc()``; the reader re-validates the
  pair with the shared normalizer before
  emitting it, so a book cannot make the
  reader fetch a colour definition or
  smuggle a declaration through a
  scrollbar-color token; a container's
  pair stamps each block inside it with
  the nearest stated pair winning whole,
  and one or three colours and any other
  value state nothing and fetch nothing;
  the colours only show where the block
  is itself a scroll container and can
  never hide the words, and printing
  resets them); the reserved scrollbar
  space a scroll container asks for is
  read beside the colours as
  ``scrollbar-gutter`` declarations reduced
  to the canonical ``stable`` or ``stable
  both-edges`` (no length, ``url()``,
  ``var()``, or ``calc()``; the reader
  re-validates the gutter with the shared
  normalizer before emitting it, so a book
  cannot make the reader fetch a gutter
  definition or smuggle a declaration
  through a scrollbar-gutter token; a
  container's gutter stamps each block
  inside it with the nearest stated gutter
  winning whole, although the property
  does not inherit in a browser, and
  ``both-edges`` alone, ``stable`` twice,
  and any other value state nothing and
  fetch nothing; the gutter only shows
  where the block is itself a scroll
  container and only ever reserves space
  beside the words, never hides them, and
  printing resets it); the pointer shape a
  block asks for is read beside the gutter
  as ``cursor`` declarations reduced to the
  one canonical keyword (no custom cursor
  image ``url(...)``, length, ``var()``, or
  ``calc()``; the reader re-validates the
  keyword with the shared normalizer
  before emitting it, so a book cannot make
  the reader fetch a cursor image or
  smuggle a declaration through a cursor
  token; a container's pointer stamps each
  block inside it with the nearest stated
  pointer winning whole, as the property
  inherits in a browser, and a custom
  image with or without a fallback
  keyword, two keywords, and any other
  value state nothing and fetch nothing;
  the pointer only changes its shape over
  the words, never hides or moves them,
  and printing resets it); the text selection a
  block asks for is read beside the pointer
  as ``user-select`` declarations reduced
  to the one canonical keyword (no
  ``url()``, length, ``var()``, ``calc()``,
  or vendor-prefixed spelling; the reader
  re-validates the keyword with the shared
  normalizer before emitting it, so a book
  cannot smuggle a declaration through a
  selection token or make the reader fetch
  anything; a container's selection stamps
  each block inside it with the nearest
  stated selection winning whole, although
  the property does not inherit in a
  browser, since its ``auto`` value still
  resolves against a ``none`` or ``all``
  parent, and two keywords and any other
  value state nothing and fetch nothing; a
  stated ``none`` only stops the words
  being selected in the reader — they stay
  on the page, in search, and in the plain
  text, a block escapes it by stating
  ``text`` of its own, the reader's own
  controls outside the block are
  unaffected, and printing resets it to
  ``auto`` so printed words stay selectable
  and copyable); the touch action a
  block asks for is read beside the
  selection as ``touch-action``
  declarations reduced to their canonical
  form (no ``url()``, length, ``var()``,
  ``calc()``, or vendor-prefixed spelling;
  the reader re-validates the form with
  the shared normalizer before emitting
  it, so a book cannot smuggle a
  declaration through a touch-action
  token or make the reader fetch
  anything; ``auto``, ``none``, and
  ``manipulation`` stand alone and the
  pan and pinch keywords combine with at
  most one x pan and one y pan beside an
  optional ``pinch-zoom``, a duplicate or
  conflicting pan and any other value
  stating nothing and fetching nothing; a
  container's touch action stamps each
  block inside it with the nearest stated
  value winning whole, although the
  property does not inherit in a browser;
  a stated ``none`` only changes which
  gestures the browser handles over that
  block in the reader — the words stay on
  the page, in search, and in the plain
  text, a block escapes it by stating a
  value of its own, the reader's own
  controls outside the block are
  unaffected, and printing resets it to
  ``auto``); the font feature settings a
  block asks for are read beside the touch
  action as
  ``font-feature-settings`` declarations reduced
  to their canonical form (at most sixteen
  settings, each a quoted four-character tag of
  ASCII letters and digits beside an integer
  from 0 to 100, sorted by tag; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed
  spelling; the reader re-validates the form
  with the shared normalizer before emitting it,
  so a book cannot smuggle a declaration through
  a feature tag or make the reader fetch
  anything; an unquoted or wrong-length tag, an
  empty list, an out-of-range number, and any
  other value stating nothing and fetching
  nothing; a container's settings stamp each
  block inside it with the nearest stated list
  winning whole, as the property inherits in a
  browser; the settings only change which glyphs
  the reader's font shows for that block — the
  words stay on the page, in search, and in the
  plain text, a block escapes a container by
  stating a list of its own, the reader's own
  controls outside the block are unaffected, and
  printing resets them to ``normal``); the font
  variation settings a block asks for are read
  beside the feature settings as
  ``font-variation-settings`` declarations reduced
  to their canonical form (at most sixteen axes,
  each a quoted four-character tag of printable
  ASCII with its case preserved beside a finite
  number bounded to -10000 to 10000, sorted by
  tag; no ``url()``, ``var()``, ``calc()``, or
  vendor-prefixed spelling; the reader
  re-validates the form with the shared
  normalizer before emitting it, so a book cannot
  smuggle a declaration through an axis tag —
  quotes and backslashes in a tag state nothing,
  and the characters an attribute value would
  read as markup or an entity are escaped on
  emission — or make the reader fetch anything;
  an unquoted or wrong-length tag, an empty list,
  an out-of-bounds number, and any other value
  stating nothing and fetching nothing; a
  container's settings stamp each block inside it
  with the nearest stated list winning whole; the
  settings only change which glyphs the reader's
  font shows for that block — the words stay on
  the page, in search, and in the plain text, a
  block escapes a container by stating a list of
  its own, the reader's own controls outside the
  block are unaffected, and printing resets them
  to ``normal``); the font language override a
  block asks for is read beside the variation
  settings as ``font-language-override``
  declarations reduced to their canonical form
  (one quoted tag of one to eight ASCII letters
  and digits, uppercased, padding spaces trimmed;
  no ``url()``, ``var()``, ``calc()``, or
  vendor-prefixed spelling; the reader
  re-validates the form with the shared
  normalizer before emitting it, so a book cannot
  smuggle a declaration through a tag — quotes,
  backslashes, and non-ASCII characters in a tag
  state nothing — or make the reader fetch
  anything; an unquoted or empty tag, a tag over
  eight characters, more than one string, and
  any other value stating nothing and fetching
  nothing; a container's override stamps each
  block inside it with the nearest stated tag
  winning whole; the override only changes which
  glyphs the reader's font shows for that block
  — the words stay on the page, in search, and
  in the plain text, a block escapes a container
  by stating a tag of its own, the reader's own
  controls outside the block are unaffected, and
  printing resets it to ``normal``); the font kerning a
  block asks for is read beside the language override as ``font-kerning`` declarations
  reduced to their canonical form (the one keyword
  ``normal`` or ``none``, lowercased; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the form with the shared normalizer
  before emitting it, so a book cannot smuggle a
  declaration through a keyword — a second keyword, a
  length, quotes, and backslashes state nothing — or make
  the reader fetch anything; any other value stamping no
  block and fetching nothing; a container's kerning
  stamps each block inside it with the nearest stated
  keyword winning whole; the kerning only changes how
  closely the reader's font fits that block's letters —
  the words stay on the page, in search, and in the plain
  text, a block escapes a container by stating a keyword
  of its own, the reader's own controls outside the block
  are unaffected, and printing resets it to ``auto``); the box decoration break a
  block asks for is read beside the isolation as ``box-decoration-break`` declarations
  reduced to their canonical form (the one keyword
  ``clone``, lowercased; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the form with the shared normalizer
  before emitting it, so a book cannot smuggle a
  declaration through a keyword — a second keyword, a
  quoted keyword, and backslashes state nothing — or make
  the reader fetch anything; ``auto`` and ``none`` are not
  values of this property and any other value stamping no
  block and fetching nothing; a container's break behaviour
  stamps each block inside it with the nearest stated
  keyword winning whole; the keyword only shows where the
  block's decoration breaks — the words stay on the page, in search, and in the plain
  text, a block escapes a container by stating a keyword
  of its own, the reader's own controls outside the block
  are unaffected, and printing resets it to ``slice``),
  the hyphenation character a
  block asks for is read beside the box decoration break as ``hyphenate-character`` declarations
  reduced to their canonical form (a quoted
  string of one to three punctuation or symbol
  characters; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the form with the shared normalizer
  before emitting it, so a book cannot smuggle a
  declaration through a mark — a quoted word, a
  longer string, a quote or markup character
  inside the string, and backslashes state nothing — or make
  the reader fetch anything; ``none`` and ``normal`` are not
  values of this property and any other value stamping no
  block and fetching nothing; a container's mark
  stamps each block inside it with the nearest stated
  mark winning whole; the mark only shows where a
  word actually breaks — the words stay on the page, in search, and in the plain
  text, a block escapes a container by stating a mark
  of its own, the reader's own controls outside the block
  are unaffected, and printing resets it to ``auto``),
  the initial letter a
  block asks for is read beside the hyphenation character as ``initial-letter`` declarations
  reduced to their canonical form (a plain
  decimal size above zero and at most ten,
  optionally followed by an integer sink of
  one to ten; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the form with the shared normalizer
  before emitting it, so a book cannot smuggle a
  declaration through a size — a third value, a
  signed, exponent, or leading-dot spelling, quotes,
  and backslashes state nothing — or make
  the reader fetch anything; ``none`` and ``auto`` are not
  values of this property and any other value stamping no
  block and fetching nothing; a container's size
  stamps each block inside it with the nearest stated
  size winning whole; the size only ever sizes a
  first letter the book itself marks — no letter is
  invented, moved, or taken from the text — the words stay on the page, in search, and in the plain
  text, a block escapes a container by stating a size
  of its own, the reader's own controls outside the block
  are unaffected, and printing resets it to ``normal``),
  the text box trim a
  block asks for is read beside the initial letter as ``text-box-trim`` declarations
  reduced to the one canonical keyword
  (``trim-start``, ``trim-end``, or
  ``trim-both``, lowercased; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the keyword with the shared normalizer
  before emitting it, so a book cannot smuggle a
  declaration through a trim — a second keyword,
  quotes, and backslashes state nothing — or make
  the reader fetch anything; ``auto`` and ``normal`` are not
  values of this property and any other value stamping no
  block and fetching nothing; a container's trim
  stamps each block inside it with the nearest stated
  keyword winning whole; the trim only ever takes
  leading space away — no word is moved, hidden, or taken from the text — the words stay on the page, in search, and in the plain
  text, a block escapes a container by stating a trim
  of its own, the reader's own controls outside the block
  are unaffected, and printing resets it to ``none``),
  the text box edge a block asks for is read beside the text
  box trim as ``text-box-edge`` declarations reduced to the
  canonical form (one keyword of ``text``, ``cap``, ``ex``,
  ``alphabetic``, ``ideographic``, or ``ideographic-ink``, or
  two naming the over edge then the under, two equal keywords
  riding as the one they name, lowercased; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the form with the shared normalizer
  before emitting it, so a book cannot smuggle a declaration
  through an edge — a third keyword, ``auto`` beside a
  keyword, quotes, and backslashes state nothing — or make the
  reader fetch anything; ``none`` and ``normal`` are not
  values of this property and any other value stamping no
  block and fetching nothing; a container's edge stamps each
  block inside it with the nearest stated edge winning whole;
  the edge only ever chooses where a trim aligns — no word is
  moved, hidden, or taken from the text — the words stay on
  the page, in search, and in the plain text, a block escapes
  a container by stating an edge of its own, the reader's own
  controls outside the block are unaffected, and printing
  resets it to ``auto``; the ``text-box``
  shorthand naming trim and edges together is
  expanded to those same two longhands in
  declaration order, an omitted longhand reset
  to its initial value, and an invalid
  component — two trim keywords, a third edge
  keyword, ``auto`` beside an edge keyword, a
  global keyword beside another — states
  nothing and fetches nothing),
  the margin trim a
  block asks for is read beside the text box trim as ``margin-trim`` declarations
  reduced to the canonical combination
  (any of ``block-start``, ``block-end``,
  ``inline-start``, and ``inline-end``, each at most once,
  single-spaced in that order, lowercased; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the combination with the shared normalizer
  before emitting it, so a book cannot smuggle a declaration
  through a trim — a repeated token, ``none`` beside another
  token, quotes, and backslashes state nothing — or make the
  reader fetch anything; ``auto``, ``normal``, and ``revert``
  are not values of this property and any other value stamping
  no block and fetching nothing; a container's trim
  stamps each block inside it with the nearest stated
  combination winning whole; the trim only ever takes
  child margin space away at the container's edges — no word
  is moved, hidden, or taken from the text — the words stay on
  the page, in search, and in the plain text, a block escapes
  a container by stating a trim of its own, the reader's own
  controls outside the block are unaffected, and printing
  resets it to ``none``),
  the initial letter alignment a
  block asks for is read beside the initial letter as
  ``initial-letter-align`` declarations
  reduced to the one canonical keyword
  (``alphabetic``, ``hanging``, or ``ideographic``,
  lowercased; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed spelling; the
  reader re-validates the keyword with the shared normalizer
  before emitting it, so a book cannot smuggle a declaration
  through an alignment — a second keyword, quotes, and
  backslashes state nothing — or make the
  reader fetch anything; ``normal``, ``none``, and ``revert``
  are not values of this property and any other value stamping
  no block and fetching nothing; a container's alignment
  stamps each block inside it with the nearest stated
  keyword winning whole; the alignment only ever aligns a
  first letter the book itself marks — no letter is invented,
  moved, or taken from the text — the words stay on
  the page, in search, and in the plain text, a block escapes
  a container by stating an alignment of its own, the reader's own
  controls outside the block are unaffected, and printing
  resets it to ``auto``),
  the font palette a block asks for is read
  beside the margin trim as ``font-palette``
  declarations reduced to the one canonical
  keyword (``normal``, ``light``, or
  ``dark``, lowercased) or a custom palette
  name as a bounded dashed identifier with
  its case preserved (the ``@font-palette-
  values`` definitions are not read, so a
  stated name is resolved by the browser
  only if defined there; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed
  spelling; the reader re-validates the
  keyword or name with the shared normalizer
  before emitting it, so a book cannot
  smuggle a declaration through a palette —
  a second keyword or name, a global keyword
  beside another value, quotes, backslashes,
  and an overlong or malformed dashed
  identifier state nothing — or make the
  reader fetch anything; ``none``, ``auto``,
  and ``revert`` are not values of this
  property and any other value stamping no
  block and fetching nothing; a container's
  palette stamps each block inside it with
  the nearest stated palette winning whole,
  and a stated ``normal`` reset switches a
  container's palette off for that block;
  the palette only ever chooses among the
  colour font's own palettes — no colour is
  invented and no word is moved, hidden, or
  taken from the text — the words stay on
  the page, in search, and in the plain
  text, a block escapes a container by
  stating a palette of its own, the reader's
  own controls outside the block are
  unaffected, and printing resets it to
  ``normal``),
  the scroll anchoring a block asks for is
  read beside the margin trim as
  ``overflow-anchor`` declarations reduced
  to the one canonical keyword (``none``,
  lowercased; no ``url()``, ``var()``,
  ``calc()``, or vendor-prefixed spelling;
  the reader re-validates the keyword with
  the shared normalizer before emitting it,
  so a book cannot smuggle a declaration
  through an anchoring — a second keyword, a
  global keyword beside another value,
  quotes, and backslashes state nothing — or
  make the reader fetch anything; ``normal``
  and ``revert`` are not values of this
  property and any other value stamping no
  block and fetching nothing; a container's
  ``none`` stamps each block inside it with
  the nearest stated ``none`` winning whole,
  and a stated ``auto`` reset does not undo
  a stilled container's stamp; the anchoring
  only ever tells the browser whether it may
  hold the scroll position against the block
  — no word is moved, hidden, or taken from
  the text — the words stay on the page, in
  search, and in the plain text, a block
  escapes a container by stating a ``none``
  of its own, the reader's own controls
  outside the block are unaffected, and
  printing resets it to ``auto``),
  the hyphenation limits a block asks for are read
  beside the hyphenate character as
  ``hyphenate-limit-chars`` declarations reduced
  to one to three canonical integers, each from 1
  to 100 (leading zeros and a leading ``+``
  dropped; no ``url()``, ``var()``, ``calc()``, or
  vendor-prefixed spelling; the reader
  re-validates the integers with the shared
  normalizer before emitting them, so a book
  cannot smuggle a declaration through a limit — a
  fourth integer, a zero, negative, fractional, or
  over-100 value, a unit or percentage, quotes,
  and backslashes state nothing — or make the
  reader fetch anything; ``none``, ``normal``, and
  ``revert`` are not values of this property and
  any other value stamping no block and fetching
  nothing; a container's limits stamp each block
  inside it with the nearest stated limits winning
  whole, and a stated ``auto`` reset does not undo
  a limited container's stamp; the limits only
  govern where a word may break — no word is
  moved, hidden, or taken from the text — the
  words stay on the page, in search, and in the
  plain text, a block escapes a container by
  stating limits of its own, the reader's own
  controls outside the block are unaffected, and
  printing resets them to ``auto``),
  the consecutive-hyphenated-line cap a block
  asks for is read beside the hyphenation limits
  as a ``hyphenate-limit-lines`` declaration
  reduced to one canonical integer from 1 to 100
  (leading zeros and a leading ``+`` dropped; no
  ``url()``, ``var()``, ``calc()``, or
  vendor-prefixed spelling; the reader
  re-validates the integer with the shared
  normalizer before emitting it, so a book
  cannot smuggle a declaration through a cap — a
  second integer, a zero, negative, fractional,
  or over-100 value, a unit or percentage,
  quotes, and backslashes state nothing — or
  make the reader fetch anything; ``none``,
  ``normal``, ``auto``, and ``revert`` are not
  values of this property and any other value
  stamping no block and fetching nothing; a
  container's cap stamps each block inside it
  with the nearest stated cap winning whole, and
  a stated ``no-limit`` reset does not undo a
  limited container's stamp; the cap only
  governs how many lines in a row may end
  hyphenated — no word is moved, hidden, or
  taken from the text — the words stay on the
  page, in search, and in the plain text, a
  block escapes a container by stating a cap of
  its own, the reader's own controls outside the
  block are unaffected, and printing resets it
  to ``no-limit``),
  the hyphenation zone a block asks for is read
  beside the consecutive-line cap as a
  ``hyphenate-limit-zone`` declaration reduced
  to one bounded canonical length or percentage
  (lengths converted approximately to em and
  clamped to 0–10em, a percentage kept as a
  percentage of the line and clamped to 0–50%,
  at most two decimal places; no ``url()``,
  ``var()``, ``calc()``, or vendor-prefixed
  spelling; the reader re-validates the length
  or percentage with the shared normalizer
  before emitting it, so a book cannot smuggle
  a declaration through a zone — a negative or
  unitless nonzero value, a second value, a
  viewport unit, quotes, and backslashes state
  nothing — or make the reader fetch anything;
  ``none``, ``normal``, ``auto``, ``no-limit``,
  and ``revert`` are not values of this
  property and any other value stamping no
  block and fetching nothing; a container's
  zone stamps each block inside it with the
  nearest stated zone winning whole, and a
  stated zero reset does not undo a zoned
  container's stamp; the zone only governs
  whether a word near the line's end may break —
  no word is moved, hidden, or taken from the
  text — the words stay on the page, in search,
  and in the plain text, a block escapes a
  container by stating a zone of its own, the
  reader's own controls outside the block are
  unaffected, and printing resets it to ``0``),
  the snapping
  only shows where the block is a scroll
  container, and printing resets it), and
  ``display`` declarations reduced to hidden or shown (only
  ``none`` and the common one-word values are read, so a
  book cannot smuggle layout through it; hidden subtrees are
  dropped whole, never rendered), and ``visibility``
  declarations reduced to shown or withheld (only
  ``visible``/``hidden``/``collapse`` are read; withheld
  words and pictures are dropped at extraction, never
  rendered, and a descendant stating ``visible`` shows only
  itself), and ``opacity`` declarations reduced to fully
  transparent or shown (only whether the stated value is
  zero or below is read, the number itself never kept;
  transparent words and pictures are dropped at
  extraction, never rendered, and no descendant statement
  brings them back), and
  ``dir``/``direction`` reduced to one of two fixed
  direction words, all rebuilt by the reader itself
  (other attributes and values are never read)
  and rebuilt around
  escaped text, so a hostile book cannot turn emphasis into
  markup; an unclosed tag ends with its block or cell instead
  of restyling the chapter. A list marker likewise survives
  only as ``ul``/``ol`` plus a bounded integer counted at
  extraction from ``start``/``value``/``reversed`` and one of
  ten allowlisted marker-style words from ``type``/
  ``list-style-type``/``list-style`` — the attribute/CSS
  text itself never
  reaches the page, so a hostile ``value`` or marker
  declaration cannot become markup. A captioned figure
  likewise survives only as the grouping of its content and
  caption blocks, rebuilt as a bare ``figure``/``figcaption``
  with no attribute or style from the book, nesting capped
  at eight levels and empty figures dropped, so a hostile
  chapter cannot flood the page with figure boxes or smuggle
  markup through a caption. An embedded raster image is shown only when it is a
  PNG/JPEG/GIF/WebP member of the archive, the manifest does not
  contradict its type, and its magic bytes match the claimed type
  (200 images / 8 MiB each at most, served `nosniff` under a sandbox
  policy, addressed by index so a request cannot name an arbitrary
  member). An embedded SVG — a document that can carry script — is
  never served as the book's bytes: it is rebuilt from an allowlist
  of drawing elements and presentation attributes (script, event
  handlers, foreign content, animation, filters, and external
  references stripped; links unwrapped; references only as
  same-document fragments; CSS kept only when it can neither fetch
  nor script), bounded at 2 MiB / 10,000 elements / depth 64, and
  refused whole past those caps.
  What remains is the content itself: a hostile book can still *say*
  and *show* anything, images sit where the chapter markup places
  them in reading order rather than in CSS layout or positioning,
  and a chapter built from CSS-positioned images (or inline SVG
  in a chapter that falls back to the HTML parse) still reads as
  almost nothing here — the verified download
  in a full reader app is the complete book.
- **Hostile PDF content in the reader.** Opening a PDF in place
  parses page content streams from a stranger's shelf, so
  extraction reads only text-showing and image-painting operators
  from them: JavaScript and actions never reach the page. Link
  annotations and the document outline are read as dictionaries
  under count/depth/title caps with loop-safe walks, and a link
  or bookmark is clickable only when its destination (explicit
  array, `/GoTo` action, or named destination) resolves to a
  page of the book's own page tree — the anchor is built from
  that page number alone, and a URI/Launch/RemoteGoTo/JavaScript
  action is dropped with its target string, which is never kept
  in the extracted data, so a hostile book cannot turn the
  reader into a signpost. Outline titles are decoded
  (PDFDocEncoding/UTF-16) and escaped like catalog metadata,
  shown strings are escaped the same way, and
  object/page/per-stream/total-decompressed/text caps bound
  decompression bombs (a capped page is noted, the rest reads),
  and object parsing itself is one forward scan under per-body,
  raw-stream, and total retained-byte budgets, so fake headers
  sharing one long tail cannot each copy it.
  Painted images are listed only when servable (invoked by the
  page or painted inline in its content stream, supported codec,
  header within dimension/pixel/count caps); inline image bytes
  are never tokenized as operators, their dictionary keys are
  whitelisted in translation, and their undeclared-length end is
  accepted only where the bytes decode as claimed, so a hostile
  picture cannot smuggle text or a second image into the page;
  JPEG bytes must agree with their magic before serving,
  raw/Flate/LZW samples are decoded under a cap derived from the
  declared dimensions and re-encoded as PNG here, and served
  images carry `nosniff` and a sandbox policy, addressed by index
  — no object number or name from the book or the request selects
  bytes. Encrypted PDFs are refused rather than guessed at. What
  remains is the content itself — a hostile book can still *say*
  and *show* anything — plus honest gaps: JPEG 2000 images outside the decoded subset (position-based progression, POC, packed headers, tile-header overrides, segment-splitting code-block styles, JP2 palette/component mapping — refused by name under length/component/tile/packet/precinct caps), JBIG2 beyond generic,
  arithmetic and Huffman symbol/text with refined instances, refinement/aggregate dictionary symbols in either coding, halftone and generic refinement regions, and images inside form
  XObjects are not shown
  (JBIG2 generic, arithmetic and Huffman symbol/text with refined instances, refinement/aggregate dictionary symbols in either coding, halftone and generic refinement regions with typical prediction, CCITT fax scanned pages and
  one-bit image-mask stencils decode under the same caps,
  JBIG2 segment headers and region sizes bounded by the stated
  page before anything is allocated, runs bounded by the stated
  width, two-dimensional rows decoded in time proportional to
  the stated size rather than its square, a stream that does
  not decode as claimed refused;
  a stencil's marks are shown black, its fill colour not
  recovered, and a colour-key `/Mask` array becomes transparency only for pixels inside its stated ranges, malformed arrays ignored),
  subset fonts without a ToUnicode map may decode as noise,
  image position follows the page rather than the layout, and
  links are listed by target page (an annotation carries no
  text, no rectangle is recovered) with jumps landing on the
  page, not an exact spot — the verified download in a full
  reader app is the complete book.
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
  loopback/private/local literal addresses refused in every
  spelling the resolver accepts — `127.1`, the single integer
  `2130706433`, hex, octal, percent-encoded hostnames, trailing-dot
  `localhost.` (a shared list must not probe the curator's LAN;
  the same judgement guards `sync-known` against hostile peer
  announcements) — every redirect hop is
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
  served sighting, and sightings expire after 30 days — so read the
  number as "sources seen lately", a prompt to adopt orphans, not
  as proof of independent copies. Signed holder statements
  (`holders publish`) relay claims from shelves never met, and the
  same rule holds harder there: a statement proves who claimed,
  not that chunks exist, fresh keys are free, so statement claims
  are shown as claimed holders and never counted, capped (256
  statements, 1,000 works each, 30-day expiry, replay of an older
  statement refused). Publishing is opt-in because the statement
  tells everyone gossip reaches what your shelf holds; a shelf that
  never publishes is simply not claimed for. A claim is a lead to
  sync from, not evidence a copy survives.
  Preservation pledges (`pledge add`) bind only the pledging shelf
  — local, unsigned, never gossiped — so a pledge is not evidence
  to anyone else that a copy exists; and because an active pledge
  overrides the pinning policy, pledging a hostile curator's
  follow ID would pin whatever that list names next, which is why
  the follow ID names the curator key and a bare series ID is
  refused.
- **Key loss and key theft.** Lose a curator key and the pseudonym is
  unrecoverable. Steal it and the thief publishes as that curator.
  Guard `curator.key` like a diary key. `doctor` warns when a key
  file is readable by other users on the machine, but it cannot
  tell whether a copy was already taken. The file's handling is
  hardened against a travelled shelf: a symlink planted at
  `curator.key` is refused rather than followed (so the shelf
  cannot be made to sign with a key the planter also holds, and
  a fresh secret is never written through a dangling link),
  non-regular and oversized key files are refused unread, a new
  key is published atomically at 0600 with no readable window,
  and a loose existing key is tightened on load. Whoever can
  write the shelf directory can still replace the key outright.
- **Silent local corruption.** Bit rot, a torn write, or a bad
  restore can damage chunks or state files while `stats` and
  `list` keep looking fine — a chunk that no longer hashes to its
  name is dropped at load without a word. `doctor` is the
  countermeasure: a read-only audit that reassembles and
  hash-verifies every held work, checks catalog signatures, and
  names unreadable state files, changing nothing. `repair` is
  the narrow fix after it: dry run by default, deleting only
  orphan chunks and chunks whose bytes no longer hash to their
  name, dropping only malformed/forged/expired state entries,
  and reporting — never touching — key files, the fail-closed
  operator-choice files, manifests, unknown files, symlinks,
  and unparseable state files, so the fix cannot silently widen
  what the shelf pins or unblock a curator. It only helps if
  run, neither tool can recover what no peer still holds
  (deleting a corrupt chunk leaves the work incomplete until a
  sync or a backup restores it), and a shelf that is never
  audited can still lose a work silently between the corruption
  and the discovery.
- **Hostile or careless backups.** A backup archive is a file
  someone hands you, so `restore` treats it as hostile: caps on
  entries and declared size before extraction, only shelf state
  files, admitted key files, and `chunks/<64-hex>` paths may be
  written, traversal/symlink/encrypted entries refuse the whole
  archive, the entry cap is read from the zip tail before the
  central directory is parsed, a manifest dated implausibly far
  in the future refuses before anything lands, every file's size
  and SHA-256 must match the manifest in a staging directory
  before anything moves into a fresh or empty target (re-checked
  at the last moment, so a directory that appeared meanwhile is
  not replaced), and restored keys and reading progress are
  owner-only. The backup direction is pinned the same way: a
  shelf file or the `chunks` directory swapped for a symlink
  mid-backup aborts it instead of archiving outside content
  under a shelf name. What that does
  not give: the manifest is unsigned, so an archive whose files
  and manifest were rewritten together verifies perfectly — it
  restores someone else's shelf, or a doctored one, and only
  `doctor`'s signature checks and the operator's judgement about
  the source stand in the way. And the archive is not encrypted:
  `backup --include-keys` makes a file as sensitive as the keys
  themselves, readable by anyone who copies it, with no way to
  tell the copy happened. Guard it like `curator.key`, encrypt it
  before it leaves the machine, and remember a backup on the
  shelf's own disk shares the shelf's fate.
- **Copyright and other law.** The protocol carries a rights field
  and lets each node choose what it hosts, but it does not decide what
  anyone may lawfully copy or distribute. Volunteers are responsible
  for what their shelf holds under the law that applies to them. The
  design goal is preservation without a central kill switch — it is
  not a legal opinion and not a shield.

- **A `127.`-prefixed public name passed the reader's rebinding
  guard (reader host-guard slice, 2026-12-13).** The loopback
  reader judged its `Host` header by prefix
  (`host.startswith("127.")`), so `127.evil.example` and
  `127.0.0.1.evil.example` — public DNS names anyone can register
  and rebind to 127.0.0.1 — were answered 200 with the whole shelf,
  exactly the attack the guard exists to stop; junk after a
  bracketed IPv6 host (`[::1]evil`) and a non-numeric port also
  passed, and binding `127.evil.example` counted as a loopback
  bind. Fix: the whole host is judged — `localhost` (trailing dot
  and special-use subdomains included) or a literal address, in
  every spelling the resolver accepts, inside loopback space —
  reusing the shared address judgement; the bind check uses the
  same whole-host test. Remaining: binding beyond loopback still
  publishes the shelf unauthenticated by the operator's choice.

## Design stance

Every limit above is stated in the open because a preservation tool
that overclaims will eventually be trusted with something irreplaceable
and fail silently. The honest promise is narrower and stronger: *no
single removal works, every copy can be verified, and keeping a work
alive is as simple as one volunteer deciding to.*

