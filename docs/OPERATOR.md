# Running a shelf — operator guide

A shelf is one volunteer's node: a spare laptop or a small server,
a data directory, and a standing choice about what to preserve.
This guide covers that choice and its limits. Everything here runs
from a checkout; there is no account and no central service.

## Start a shelf

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf --name my-shelf stats
.venv/bin/python -m cypherlibrary.cli --data ./shelf add book.pdf \
    --title "Some Title" --author "Some Author" --language pt \
    --tags history --license "Public domain"
.venv/bin/python -m cypherlibrary.cli --data ./shelf read   # local reader
.venv/bin/python -m cypherlibrary.cli --data ./shelf serve --port 8788
```

`add` pins the work: putting a book on your own shelf by hand is an
explicit act and always wins over the policy below. The first `add`
creates `curator.key` in the data directory — it signs your catalog
records pseudonymously. Back it up like a diary key; losing it means
publishing under a new pseudonym, and anyone who copies it can sign
as you. Reading and searching never need it.

## Choose what to preserve: the pinning policy

By default a sync pins everything a peer offers. That is the wrong
default for a small disk and a specific mission, so set a policy
once; it is stored in the data directory (`policy.json`) and every
later sync obeys it:

```bash
# Portuguese history, PDF or EPUB, nothing over 50 MB per work
.venv/bin/python -m cypherlibrary.cli --data ./shelf policy set \
    --language pt --tag history --format pdf --format epub \
    --max-work-mb 50
.venv/bin/python -m cypherlibrary.cli --data ./shelf policy show
.venv/bin/python -m cypherlibrary.cli --data ./shelf policy clear
```

Each option may repeat; an omitted option means no restriction on
that dimension, and a work must pass every dimension you set. The
catalog still replicates in full — your shelf knows about works it
does not keep, and search says "catalog only" for those.

Two filters deserve care:

- **Language, tags, and format are curator-asserted metadata.** A
  spammer can label anything "history". Pinning by subject alone
  trusts whoever asserts the subject.
- **`--curator <public-key-hex>` and `--collection <follow-id>`
  cannot be faked that way.** Only records actually signed by that
  curator, or works actually listed in that signed collection, get
  pinned. For a collection, `collection list` shows two IDs: the
  follow ID (`cl1ser-...@<curator-key>`) tracks the curator's
  current version as they sign updates (`collection publish` /
  `collection update --add/--remove`), while a version ID
  (`cl1col-...`) pins exactly that version forever. Prefer the
  follow ID for a living list; if a list forks (two signed
  versions claim to be newest), series-followers pin nothing from
  it until the curator publishes a new series. For a shelf with a mission ("this curator's shelf of
  banned books"), prefer these, alone or combined with language.

Narrowing the policy never deletes anything: works already pinned
stay pinned until you unpin them. A corrupt `policy.json` stops the
node from starting rather than silently reverting to "pin
everything" — fix the file, or delete it knowing that means pinning
everything again.

## Bound the disk

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    --max-storage-mb 2000 sync http://peer.example:8788
```

With a budget, sync skips works that would push stored chunks past
it (counted as `skipped`) instead of filling the disk. Incomplete
works kept for resumable fetching have their own separate cap
(512 MiB by default), so a peer withholding final chunks cannot eat
the whole budget with partials. `stats` shows chunk bytes, pinned /
held / pending / declined counts, and the active policy.
Full-text search keeps a derived cache of extracted text in
`fulltext_index.json` (at most 2,000 works / 20M characters, oldest
evicted; `stats` shows `fulltext_indexed_works`). It is never synced
or bundled, and deleting it loses only search speed — the next
search re-extracts. Unpinning a work drops its cached text with its
bytes.

## Remove a work from your shelf

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf unpin cl1-<hash>
.venv/bin/python -m cypherlibrary.cli --data ./shelf allow cl1-<hash>
```

`unpin` prunes the work's chunks (chunks shared with other works
stay), keeps the catalog record, and remembers the decision: later
syncs will not quietly re-pin it. `allow` lifts that memory; the
next sync may pin it again, subject to policy. Unpinning is your
right as a volunteer — no one can force your shelf to host a work,
and equally your unpin deletes nothing anywhere else. A work
survives exactly as long as at least one shelf keeps it.

## Seed a starter shelf

Two reviewed passes turn existing collections into signed records
on your shelf. Both are dry runs until `--apply`; read the plan
before your key vouches for it.

```bash
# A folder of EPUB/PDF/TXT/MD you already have:
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    add-many ./books --license "Public domain" --apply

# Works already hosted by a public-domain/open-access collection,
# named by a curator's fetch list (URLs + asserted license,
# optional sha256 pin of the exact bytes):
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    fetch-list starter.json            # dry run: dials nothing
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    fetch-list starter.json --apply
```

`fetch-list` is HTTPS-only and refuses loopback/private addresses
unless you pass `--allow-http` / `--allow-private` (a LAN
collection of your own). A work whose rights are stated nowhere —
list entry, shared `--license`, or the file itself — is skipped,
and a file stating a different title or rights than the list is
reported. Only fetch lists from curators you trust: a DNS name can
resolve inside your network even when the address looks public.

## Be findable, sync, back up

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf announce http://host.example:8788
.venv/bin/python -m cypherlibrary.cli --data ./shelf peers
.venv/bin/python -m cypherlibrary.cli --data ./shelf sync-known
.venv/bin/python -m cypherlibrary.cli --data ./shelf export-directory peers.json
.venv/bin/python -m cypherlibrary.cli --data ./shelf import-directory peers.json
.venv/bin/python -m cypherlibrary.cli --data ./shelf export-catalog backup.json
.venv/bin/python -m cypherlibrary.cli --data ./shelf import-catalog backup.json
```

Announcing publishes where your shelf lives, under a node key
separate from your curator key; do it only if you want to be found.
Learning a peer's announcement never dials it — `sync-known` is the
explicit action, and it refuses loopback/private addresses unless
you pass `--allow-private` for a LAN. A peer directory file is how
a shelf that knows nobody yet gets started, and how you pass on the
peers you know: `export-directory` signs the fresh announcements
you know under your curator key (your own announcement is left out
unless you pass `--include-own`, so publishing does not link your
curator identity to your shelf's address; entries expire with their
announcements, so re-export to stay current), and
`import-directory` verifies the publisher's signature and every
entry, reports what it learned and what it refused, and dials
nothing. A publisher can list shelves that do not exist or are not
honest, so import directories only from publishers whose judgement
you mean to use. A catalog bundle is a backup
of records, collections, manifests, and fresh announcements — no
work bytes, no keys — so back up the data directory itself (chunks
and keys included) if the shelf matters.

## Watch for orphans: replication health

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf health
.venv/bin/python -m cypherlibrary.cli --data ./shelf health --min-copies 5 --all
```

`health` lists the works with the fewest known copies first:
*orphans* (no known copy anywhere, including here — adopt one by
syncing from a shelf that holds it) and *at-risk* works (below
`--min-copies`, default 3 — keep pinning yours and ask another shelf
to pin it too). The count is this shelf plus sources seen serving
verified chunks during sync in the last 30 days. A shelf that only
lists a work's manifest is shown as *claiming* and never counted —
listing proves nothing about holding chunks — and sightings expire,
so sync regularly to keep the picture current. Counts are of
sources seen, not proven independent nodes: one operator behind
many addresses inflates them, and shelves you never met are
invisible.

When a collection matters enough that this shelf should keep it
whatever the policy says, pledge it:

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    pledge add cl1ser-...@<curator-key> --until 2027-12-31 \
    --note "starter commons"
.venv/bin/python -m cypherlibrary.cli --data ./shelf pledge list
```

While the pledge is active, sync pins the collection's works even
when the pinning policy or an earlier `unpin` would refuse them,
and `unpin` refuses them — remove the pledge first
(`pledge remove <target>`; removing deletes nothing by itself).
A follow ID tracks the curator's updates; a version ID
(`cl1col-...`) keeps that version only. `pledge list` says whether
each pledge is being kept — *incomplete* names the missing works
(sync from a shelf that holds them), *unknown* means the
collection has not reached this shelf yet, *expired* means it
stopped binding (pledge again to renew). The disk budget still
applies: a pledge cannot keep what does not fit, and `pledge list`
will keep saying *incomplete* until it does.

## Honest limits

- NAT traversal is one slice deep: `map-port` asks the home
  router (UPnP) to forward the shelf's port for a bounded lease
  and prints the address to announce; `unmap-port` removes it.
  Nothing maps a port on its own. Behind carrier-grade NAT or a
  second router it cannot help — the result warns instead of
  claiming success — and there is no hole punching or relay yet,
  so some shelves stay pull-only. Announce only an address that
  actually answers — and check before you announce:

  ```bash
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      check-address http://host.example:8788
  ```

  `check-address` classifies the address (loopback, private LAN,
  carrier-grade NAT shared space where home port forwarding cannot
  help, public, DNS name) and probes its `/info`, dialing only the
  address you typed. `announce` warns when the address is one
  `sync-known` skips by default, and `serve` bound to loopback
  (the default) says only this machine can sync from it — use
  `--host 0.0.0.0` plus a forwarded port for peers elsewhere.
  Checking from your own machine or LAN cannot prove the internet
  path: a LAN route may answer where the internet cannot, and many
  routers refuse to hairpin your public address back inside, so a
  local failure does not prove forwarding is broken either. The
  verdict that counts comes from another network. While a mapping
  lasts anyone on the internet can reach the sync port; the lease
  expires on its own (re-run `map-port` to renew), and UPnP is
  unauthenticated — any LAN device can ask the router to open
  ports — so disable UPnP and forward by hand if that is not
  acceptable on your network.
- Anonymity transport, first slice: `sync <url> --proxy
  socks5://127.0.0.1:9050` and `sync-known --proxy ...` route every
  connection through a local SOCKS5 proxy (the interface an
  anonymity network's client offers on your machine; the port is
  whatever that client listens on) instead of dialing peers
  directly. Peers then see the proxy network, not your address;
  hostnames are resolved by the proxy, so `.onion` shelf addresses
  work and peer names stay out of your DNS lookups; and if the
  proxy is down or refuses, the sync fails — it never falls back
  to dialing directly. Only proxies needing no authentication are
  supported. To *serve* without publishing your address: run
  `serve` on loopback (the default) and let your anonymity
  network's forwarding expose that port under its own address
  (for example a `.onion` address), then `announce` that address;
  readers sync from it with `--proxy`. Behind same-machine
  forwarding every client looks like loopback, so add
  `serve --rate-limit-loopback`. Honest limits: plain HTTP through
  a proxy is readable at the proxy's exit unless the peer address
  is `.onion` or HTTPS, announcing a clearnet address still
  publishes where the shelf lives, `fetch-list` and
  `check-address` do not use the proxy yet, and the anonymity is
  whatever the proxy network itself provides.
- Policy filters asserted metadata except for curator/collection
  filters, as above. A known spammer can be blocked with
  `trust block <curator-key>` (the full 64-hex key `search` and the
  reader's curator page show; `trust list` / `trust unblock` manage
  it): their records and collections are refused at sync and bundle
  import and purged from this shelf, while works already pinned
  stay until you `unpin` them. `trust export <file>` publishes
  your list as a signed file other operators may adopt; `trust
  import <file>` previews someone else's (publisher, how many keys
  are new) and blocks nothing until `--apply`, skipping your own
  key and the publisher's. Adopt only lists from publishers whose
  judgement you trust — the signature proves who published it, not
  that its entries deserve blocking. Blocking is per-key — a
  spammer can mint a new key — and reputation is still roadmap
  work.
- If **your own curator key leaks**, revoke it:
  `key revoke --successor <new-key> --reason "key leaked"`. The
  signed statement gossips on sync and travels in catalog bundles;
  shelves that learn it purge and refuse everything the old key
  signed, and `add` refuses to sign with it here. Revocation is
  irreversible and terminal, so spread it (sync with peers,
  `export-catalog` and hand the file around) — a shelf that never
  meets one that learned it will not know. For planned succession
  without a leak, `key rotate <successor-key>` keeps your existing
  catalogue welcome and refuses only later-dated material from the
  old key; then put the successor's private key in `curator.key`
  and keep the old key backed up offline in case you later need to
  revoke it outright. `key status` / `key list` show what this
  shelf has learned. Whoever holds a key can revoke or rotate it,
  so act before a thief does.
- Serving is rate-limited by default: each client IP and all
  clients together get a small catalog budget and a generous
  chunk budget, excess requests get `429` with `Retry-After`
  (honest sync clients wait it out), and simultaneous requests
  are capped (`503` when full). Loopback is exempt; if you put a
  reverse proxy on the same machine in front of the shelf, add
  `--rate-limit-loopback` or every remote client looks local and
  unpaced. `--no-rate-limit` turns pacing off — trusted LAN
  only. The limits bound request rate, not a day's total, and a
  flood can still spend the global budget while it lasts.
