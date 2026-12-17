# Running a shelf — operator guide

A shelf is one volunteer's node: a spare laptop or a small server,
a data directory, and a standing choice about what to preserve.
This guide covers that choice and its limits. Everything here runs
from a checkout; there is no account and no central service. The
commands below also run unchanged from the single-file app —
`python3 cypherlibrary.pyz --data ./shelf ...` in place of
`.venv/bin/python -m cypherlibrary.cli --data ./shelf ...` — which
needs no install and nothing beyond Python 3.10+ (build it with
`scripts/build_zipapp.py`; it is not a signed native installer and
has no auto-update, and its fallback signing is slower and not
constant-time, so a shelf that publishes regularly is better served
by the installed package). On Debian-style Linux,
`scripts/build_deb.py build . dist` builds a native `.deb` package
installing the `cypherlibrary` command, a clickable
`cypherlibrary-reader` entry (per-user shelf under the XDG data
directory), and the single-file app they run; it is unsigned for now
(signing pending a maintainer certificate decision), declares
`python3 (>= 3.10)` as a dependency, and has no maintainer scripts.
Verify a downloaded package before installing it:
`scripts/build_deb.py verify <package.deb> <package.deb.sha256>`.
On macOS, `scripts/build_macos_app.py build . dist` builds a
clickable `CypherLibrary.app` bundle as a `.zip` (launcher opening
the reader on a per-user shelf under
`~/Library/Application Support/CypherLibrary`, overridable with
`CYPHERLIBRARY_DATA`); it is unsigned and not notarized, so the
first launch warns and needs a right-click Open, Python 3.10+ must
already be installed, and there is no auto-update. Verify it the
same way before opening:
`scripts/build_macos_app.py verify <package.zip> <package.zip.sha256>`.
On Windows, `scripts/build_windows_package.py build . dist` builds
a `CypherLibrary` folder as a `.zip` (double-click
`CypherLibrary.cmd`; launcher opening the reader on a per-user
shelf under `%LOCALAPPDATA%\CypherLibrary`, overridable with
`CYPHERLIBRARY_DATA`, interpreter overridable with
`CYPHERLIBRARY_PYTHON`); it is unsigned, so SmartScreen may warn on
first launch; no Python install is needed (the embeddable
interpreter is bundled), and there is no auto-update. Verify it the same way before opening:
`scripts/build_windows_package.py verify <package.zip>
<package.zip.sha256>`.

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
  pinned. For a collection, `collection list` shows two IDs
  (one page of collections at a time; `--limit`/`--offset` walk
  it, `--limit 0` shows all remaining): the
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
evicted; `stats` shows `fulltext_indexed_works`). Each entry is
authenticated under a local key (`fulltext_index.key`) that is
never synced, bundled, or backed up, so an index copied from
elsewhere is not trusted and its works are simply re-extracted.
Deleting either file loses only search speed. Unpinning a work
drops its cached text with its bytes.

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

The fastest start is the bundled seed collection — four short
works written for CypherLibrary and dedicated to the public
domain (CC0), pinned and published as a signed collection under
your curator key, idempotently:

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf commons seed
```

It is a starting point so a fresh shelf is not empty, not a
curated library of classics. Seeding is safe to re-run: it
repairs a tampered seed chunk or a record stating different
rights instead of calling them current, and it refuses — before
signing or pinning anything — if your key is blocked, revoked,
or rotated away on this shelf, or your starter collection is
forked or duplicated, rather than silently starting a second
series with the same name. From there, two reviewed passes turn existing collections into signed records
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

## Hand a starter collection to volunteers: commons

When a collection on your shelf is worth asking other shelves to
keep, package it as one file instead of handing out a follow ID
and hoping:

```bash
# Curator side — refuses if any listed work states no license or
# provenance; never overwrites an existing file:
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    commons build cl1ser-...@<curator-key> starter.json

# Volunteer side — check first (touches no shelf), then commit:
.venv/bin/python -m cypherlibrary.cli commons verify starter.json
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    commons adopt starter.json --until 2027-12-31
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    sync https://<a-shelf-that-holds-the-works>
```

`build` warns about works your shelf does not hold yet — package
only what you can serve, or say plainly that you cannot. `verify`
recomputes the totals and cross-checks every work against its
signed record, so the disk cost and the rights claims a volunteer
is committing to are the signed ones; it exits 1 on problems and
0 when only warnings remain. `adopt` imports the catalog and
pledges the collection (see pledges above): nothing is dialed,
and the next sync pins the works subject to the blocklist, key
revocation, and the disk budget. License and provenance in the
package are the curator's signed claims — verified as present,
never as true — so adopt collections from curators whose
judgement you mean to take. If your shelf already knows a newer
version of the collection, or holds one branch of a fork at the
package's version, adopt refuses whole: the pledge would track
that newer or forked list, not the one the package describes —
pledge the follow ID directly if that is the commitment you
mean. The bundled `commons seed` collection
can be packaged and handed on the same way.

## Connect automatically: the reader's network page

Operators can run `serve` + `sync-known` by hand (below), but a
common reader should not need a terminal. The reader's **Network**
page is the automatic connection, and it is **off until switched
on** — the choice persists in `network.json` in the data directory,
a missing or corrupt file means off, and no update switches it on.
Off means zero network: no socket, no announcement, no node key
minted.

Switched on, the service (`cypherlibrary/network.py`):

- serves the shelf read-only on the configured port (default 8788,
  next free port if taken) with tighter rate limits and a
  16-connection cap than a bare `serve`;
- announces a signed, expiring peer announcement under `node.key`
  (never the curator key) and refreshes the holder statement;
- asks the home router to forward the port (UPnP, then NAT-PMP,
  then PCP, bounded one-hour leases) unless that option is off, and
  announces the public address that results. Behind carrier-grade
  NAT the mapping cannot help and the page says so: the shelf still
  pulls, it just cannot be pulled from directly (relay and hole
  punching below remain the operator paths for that);
- discovers shelves three replaceable ways, none indispensable:
  a public distributed discovery table (KRPC `get_peers` /
  `announce_peer` under this network's info-hash; the entry-point
  addresses in `network.json` are routing hints anyone may replace,
  and the table is kept by its participants), gossip introductions
  (`/peers` from every shelf synced with, each announcement
  verified), and manual paths (peer addresses, meeting points —
  a shelf address or a signed directory file URL ending in
  `.json` — and invite files imported on the page);
- syncs the catalog every 10 minutes (and on connect, on wake, and
  on "Sync now"), each round with up to 12 peers in rotation over
  the candidate list, in batches. The catalog learned from one
  peer — third-party records included — is re-served to the next,
  under the same blocklist, trust, and anti-spam budgets, so the
  catalog converges transitively (A -> B -> C) with no centre;
- fetches chunks automatically only for followed curators,
  pinning-policy matches, and pledges. Everything else is
  catalog-only until the reader clicks download on the work page,
  which fetches that one work verified and resumable. Automatic
  rounds run tighter budgets than an operator round (64 new
  curators, 2,000 new items, 2,000 items per curator, 256 MiB
  fetched per round) plus a cumulative network download cap
  (default 5 GiB, adjustable on the page);
- refuses non-public gossip/discovery addresses by default,
  including discovery-table entry points and nodes named in
  table replies, and meeting-point directory URLs (`.json`) on
  the local network. A peer address the reader typed by hand is
  dialed as typed — that typing is the consent, and it is how a
  second computer at home is reached — while addresses learned
  from invites, gossip, or the table need the page's explicit
  local-network option. The round budgets above are one budget
  for the whole round: batches and newly discovered peers spend
  from the same pool, so splitting a round cannot multiply the
  caps or the cumulative download limit. An invite file carries
  the shelf's public and local-network addresses (loopback only
  when no real address exists), so it is handed to chosen people.

Disconnecting stops announcing (the own announcement is dropped),
serving, discovery, and syncing — a round in flight stops between
batches and starts nothing new — and asks the router to remove the
mapping (the bounded lease expires regardless). Copies of the
announcement other shelves learned expire on their own. Content
still downloads only from a holder that is online: catalog
convergence does not conjure bytes, and the page states that limit
in plain words.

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

`peers` lists the announcements you know one page at a time
(100 by default; `--limit`/`--offset` walk the list,
`--limit 0` shows all remaining), like `list`. Announcing
publishes where your shelf lives, under a node key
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
work bytes, no keys — so use `backup` (below) for the shelf
itself if it matters. Importing one is budgeted like a sync: one
bundle may admit at most 256 curator keys your shelf has never
seen, 10,000 new records/collections from them, and 10,000 new
items from any single curator (`import-catalog
--max-new-curators` / `--max-new-curator-items` /
`--max-items-per-curator`; 0 admits none of that kind, -1 takes
the file whole). Excess is deferred — counted in the import
report, not stored, its manifests not kept — so read the
deferred counts before importing the same file again to admit
the next slice of a catalog you trust, or block keys you do not
want first.

## Check the shelf itself: doctor

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf doctor
.venv/bin/python -m cypherlibrary.cli --data ./shelf --max-storage-mb 20000 doctor --json
```

`doctor` is a read-only integrity audit of the shelf on disk. Run
it on a schedule (weekly is a sane start), after a crash or power
cut, after restoring a backup, and whenever a disk starts looking
unhealthy. Bit rot is quiet: a chunk can flip a byte while `stats`
and `list` keep looking fine, and the loss surfaces only when a
reader asks for the work — possibly after every other shelf that
held it is gone. Doctor reassembles and hash-verifies every held
work, checks catalog signatures, counts pending partials and
orphan chunks, and names any state file it cannot read, each
finding with a suggested next step. It changes nothing: no
deleting, no repairing, no syncing. It does hash every held byte,
so a large shelf takes a while.

Reading the output: a **PROBLEM** means something you meant to keep
is damaged or unreadable — usually fixed by syncing the work again
from a peer that holds it, or restoring the named file from a
backup; the exit code is 1, so a scheduled check can alert on it.
A **warning** means waste or staleness (orphan chunks, expired
announcements, over the disk budget) and exits 0. `--json` gives
the same report to scripts. If doctor reports a corrupt chunk and
`health` says no other copy is known, that work is at risk now:
sync from anywhere that still has it before doing anything else.
For the damage doctor names that is safe to fix mechanically,
there is `repair` (next section).

## Repair the shelf safely: repair

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf doctor
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    backup ./shelf-before-repair.zip
.venv/bin/python -m cypherlibrary.cli --data ./shelf repair
.venv/bin/python -m cypherlibrary.cli --data ./shelf repair --apply
.venv/bin/python -m cypherlibrary.cli --data ./shelf doctor
```

That order is the whole procedure: `doctor` to see the damage,
`backup` so the pre-repair shelf survives whatever happens next
(repair creates no backup itself), `repair` as a dry run to read
exactly what would change, `repair --apply` to do it, `doctor`
again to audit the result, and then a sync for any work repair
left incomplete.

`repair` works directly on the data directory like `doctor`,
never loading a node, and deletes or rewrites only what is
provably safe: orphan chunks no held or pending manifest
references; referenced chunks whose bytes no longer hash to
their name (already unusable — the manifest, pin, and catalog
record stay, so the next sync re-fetches the missing chunks and
the report names the affected works); entries in the
catalog/peer/holder state files that fail parsing or signature
verification, plus expired announcements and holder statements,
with every valid entry kept as it was; and malformed entries in
`pinned.json`, while valid pins are kept even when their
manifest is missing — repair never silently unpins. Running it
twice is safe: the second `--apply` reports nothing to do.

What it will not do matters as much. It cannot recover lost
bytes: a work whose corrupt chunk was deleted stays incomplete
until a sync from a peer that holds it (or a backup restore)
brings the chunk back, and if no peer holds it, that copy is
lost — check `health` before assuming. Key files, the
fail-closed operator-choice files (`trust.json`, `policy.json`,
`declined.json`, `pledges.json`, `key_statements.json`),
manifests, unknown files, and symlinks are reported, never
touched or followed; a state file that is not readable JSON at
all is left exactly as it is, with the remedy named (restore a
backup, or move it aside yourself and rebuild by syncing), and
orphan cleanup is refused while any manifest is unreadable,
because then no chunk can be proven orphan. Exit code 1 means
unrepairable problems remain (missing chunks, unreadable
files); 0 means nothing to repair or the repairs applied
cleanly. `--json` gives the same report to scripts.

## Back up the shelf, and restore it

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf doctor
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    backup ./shelf-2026-12-12.zip
.venv/bin/python -m cypherlibrary.cli --data ./shelf \
    backup ./shelf-with-keys.zip --include-keys
.venv/bin/python -m cypherlibrary.cli --data ./shelf-restored \
    restore ./shelf-2026-12-12.zip
```

`backup` writes one archive holding the shelf's state files and
chunks, with a manifest of sizes and hashes. It reads the data
directory directly and changes nothing on the shelf, and it
refuses to overwrite an existing archive — date the file names
and keep the old ones until the new one is verified. Run
`doctor` first: a backup of a damaged shelf faithfully backs up
the damage, and finding that out at restore time is the worst
moment. Unknown files and symlinks in the data directory are
skipped and listed in the output, not swept in (past a thousand,
they are counted rather than named); the derived full-text index
is left out and rebuilt after a restore.

Keys are the decision to make on purpose. Without
`--include-keys`, a restored shelf holds the works and catalog
but signs as a new pseudonym — fine if the keys live in your own
password manager or on paper. With `--include-keys`, the archive
*is* the keys: it is not encrypted, and anyone holding the file
can sign as you. Store it like a key, encrypt it yourself before
it leaves the machine, and never put it where you would not put
`curator.key` itself.

Keep a copy off this machine. A backup on the same disk protects
against an accidental delete, not against the disk dying, the
laptop being stolen, or the house flooding — the same bad days
the shelf exists for. Another disk, another building, or storage
you control elsewhere; a backup you have never restored is a
hope, so restore one into a scratch directory now and then and
let the built-in check speak.

`restore` writes only into a fresh or empty `--data` directory:
move the old shelf aside yourself first, because restore never
merges or overwrites. The archive is checked like hostile input
(paths, sizes, and every file's hash against the manifest)
before anything lands, and a failed restore leaves the target
untouched. When it succeeds it runs `doctor` on the restored
shelf and exits 1 if the audit finds problems — the files stay
restored, since they are what the backup held, but fix what
doctor names (usually syncing the damaged works from a peer)
before relying on the shelf. Restored key files and your reading progress come back
owner-only; check the output says whether keys were included at
all, so a missing pseudonym is a known fact, not a surprise. A
backup whose manifest claims it was made implausibly far in the
future is refused before anything is restored — check the clock
on the machine that made it.

## Rehearse the bad days: drill

```bash
.venv/bin/python -m cypherlibrary.cli drill
.venv/bin/python -m cypherlibrary.cli drill mass-node-loss
.venv/bin/python -m cypherlibrary.cli drill key-compromise --json
```

`drill` rehearses the two network-shaped bad days end to end —
mass node loss (an origin and most shelves deleted; a fresh
reader must still retrieve verified works from the survivor,
`health` must flag them at-risk, and a work whose every holder
is gone must stay honestly unavailable) and curator key
compromise (junk signed with a leaked key pins, then the owner's
signed revocation naming a successor propagates by sync and by
catalog bundle, purges the junk, and signing with the dead key
is refused). It runs entirely in temporary directories with
synthetic works and in-process sync: nothing dials the network
and your shelf is never opened, read, or created, so `--data`
does not even need to exist. Exit code 0 means every step
passed; `--json` serves scripts and release checks.

Run it after upgrading, before trusting a new build with a real
shelf, and any time you want the promises in this guide checked
rather than believed. A failed step is a finding about the
software, not about your shelf. What a passing drill does not
prove: that a living network of independent shelves exists, that
your peers are reachable, or that enough copies of anything you
care about are actually out there — that is `health`, pledges,
and other volunteers, not a rehearsal on one machine.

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
many addresses inflates them. The shown rows page like `list`
(100 by default; `--limit` / `--offset` walk them, `--limit 0`
shows all remaining shown works), while the summary counts and
closing explanation still cover every row and print on every
page. Its pledge warnings page independently with
`--pledge-limit` / `--pledge-offset` (same defaults), so many
unkept pledges cannot flood every health page.

Shelves you never met can still appear as *claimed* holders, if
they chose to publish a signed holder statement and gossip relayed
it to you. Publish your own so other shelves can see your claims
the same way:

```bash
.venv/bin/python -m cypherlibrary.cli --data ./shelf holders publish
.venv/bin/python -m cypherlibrary.cli --data ./shelf holders list
```

`holders publish` signs the works this shelf holds complete under
the node key (never the curator key), valid 7 days; re-publish to
refresh it or to drop works you no longer hold. It is explicit
only — nothing publishes on serve, announce, or sync — because the
statement tells everyone gossip reaches what your shelf holds.
Claims are shown in `health` and never counted as copies: anyone
can mint a key and claim anything, so a claim is a lead (sync from
that shelf and see), not evidence. `holders list` pages like
`list` (100 by default, `--limit 0` for all remaining
statements).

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
will keep saying *incomplete* until it does. `pledge list` pages
like `list` (100 by default, `--limit 0` for all remaining
pledges), a pledge's lines never split across pages.

## Honest limits

- NAT traversal is one slice deep: `map-port` asks the home
  router (UPnP; `--protocol nat-pmp` or `--protocol pcp` for
  routers that offer NAT-PMP or PCP instead, `--gateway` to
  name the router when the default gateway cannot be read) to
  forward the shelf's port for a bounded lease and prints the
  address to announce; `unmap-port` (same `--protocol`)
  removes it. PCP identifies a mapping by a random nonce: it
  is recorded owner-only in `pcp-mapping.json` in the data
  directory, re-running `map-port --protocol pcp` renews the
  same mapping, and the printed nonce deletes it later with
  `unmap-port --protocol pcp --nonce <hex>` if that record is
  lost; with no recorded or given nonce, unmap refuses rather
  than claiming a removal it cannot name. PCP retransmits on
  a slower schedule than NAT-PMP (first retry after about 3
  seconds), so raise `--timeout` on a slow gateway. If the gateway
  grants a different external port or a shorter lease than
  asked, the output says so and the granted address is the one
  to announce.
  Nothing maps a port on its own. Behind carrier-grade NAT or a
  second router it cannot help — the result warns instead of
  claiming success. Integrated hole punching carrying shelf
  traffic exists as a first slice (`punch-serve`/`punch-sync`,
  below), but a shelf
  no inbound connection can reach can serve through a relay
  someone reachable runs: the relay operator starts
  `relay-serve` (HTTPS with `--tls-cert/--tls-key` if the path
  matters) and shares its registration token only with shelf
  owners they are willing to carry; the shelf runs
  `serve --via-relay <relay-url>` with that token
  (`CYPHERLIBRARY_RELAY_TOKEN` keeps it out of the process list),
  dials out, and prints the `<relay>/s/<shelf-id>` address to
  announce. The relay sees the catalog and chunks it carries and
  can withhold them, but cannot forge them — signatures and
  hashes verify at the syncing peer as usual. The shelf id is
  derived from the shelf's secret (owner-only in `relay.json`),
  so another token holder cannot claim your announced address
  after the relay prunes your shelf or restarts; an identity
  created before that derivation moves once to the derived id on
  first load — re-announce the printed address after upgrading.
  It is not anonymity: the relay knows the shelf's address. Announce only an address that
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
  verdict that counts comes from another network. To learn what
  address the outside sees for this machine in the first place,
  ask a STUN server you choose (there is no default server, and
  nothing asks on its own — the server learns your address, so
  pick one whose operator may know it):

  ```bash
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      reflexive-address stun.example.org:3478
  ```

  The answer is the UDP mapping toward that server, classified
  like `check-address` classifies: a public address means the
  home NAT is the only one in the way (`map-port` territory), a
  carrier-grade NAT shared address means the provider's NAT is
  in front and only a relay will carry inbound sync. It is
  diagnosis, not hole punching — the mapping may be
  endpoint-dependent, nothing keeps it alive, and it is not an
  address to announce for the TCP shelf. The reply is
  unauthenticated, so cross-check it before trusting it. To
  test whether a UDP hole-punch path would open between two
  NATted machines, both operators exchange reflexive addresses
  and run, at roughly the same time:

  ```bash
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-probe <peer-reflexive-host:port> \
      --local-port <port reflexive-address reported> \
      --token <token agreed with the other operator>
  ```

  It sends tiny probes for up to 30 seconds by default (at most
  120) and reports whether the peer's probes arrived from the
  exact address asked; a probe arriving from the peer's IP on a
  different port is named, which is the symmetric-NAT tell. The
  token is optional but recommended: only its hash travels, and
  it filters stray datagrams — it does not authenticate the
  peer. Success proves a UDP path existed during the window
  only: it does not make the TCP shelf reachable, nothing keeps
  the mapping alive afterwards, and it fails under symmetric or
  carrier-grade NAT. To actually sync over that path, the shelf
  owner runs `punch-serve` toward the reader's reflexive
  address while the reader runs `punch-sync` toward the shelf's,
  at roughly the same time, with the same `--local-port` and
  `--token` choices as the probe:

  ```bash
  # shelf side
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-serve <reader-reflexive-host:port> \
      --local-port <port reflexive-address reported> \
      --token <token agreed with the other operator>
  # reader side, at roughly the same time
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-sync <shelf-reflexive-host:port> \
      --local-port <port reflexive-address reported> \
      --token <token agreed with the other operator>
  ```

  CypherLibrary (LIV) then serves the same read-only catalog
  and chunks a relay would carry, fragmented over UDP with
  retransmission, only to that peer and only after it proves it
  can receive at its address; the reader verifies everything
  exactly as an HTTP sync does. While the window is open both
  sides keep their NAT mappings warm with tiny probes (the
  serving side every second, the syncing side after 15 idle
  seconds), so a slow local ingest between chunk fetches does
  not let the reader's mapping lapse mid-sync. To skip the
  hand-copying of address and token, the shelf owner instead
  writes a signed punch invite and hands the file to the reader
  however they already talk:

  ```bash
  # shelf side: name your own reflexive address
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-invite <shelf-reflexive-host:port> invite.json \
      --minutes 60
  # reader side, before anything dials: who signed this?
  .venv/bin/python -m cypherlibrary.cli \
      punch-invite-check invite.json \
      --expect-inviter <shelf operator's curator key>
  # reader side, inside the window: the file, plus the inviter
  # expectation enforced again at dial time
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-sync --invite invite.json \
      --expect-inviter <shelf operator's curator key> \
      --local-port <port reflexive-address reported>
  # shelf side, at roughly the same time: the reader's address
  # is still named by hand, the token comes from the invite
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-serve <reader-reflexive-host:port> \
      --invite invite.json \
      --local-port <port reflexive-address reported>
  ```

  Or skip hand-copying the reader's address too: the reader
  issues their own invite naming the *reader's* reflexive
  address and hands it to the shelf owner, who serves toward
  the address and token in that file, checking the reader key
  they expected (learned out of band, like the file delivery):

  ```bash
  # reader side: name your own reflexive address
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-invite <reader-reflexive-host:port> reader-invite.json \
      --minutes 60
  # shelf side, inside the window: no peer address to type
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-serve --reader-invite reader-invite.json \
      --expect-inviter <reader's curator key> \
      --local-port <port reflexive-address reported>
  # reader side, at roughly the same time: the token comes
  # from your own invite, the shelf's address is still typed
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-sync --own-invite reader-invite.json \
      <shelf-reflexive-host:port> \
      --local-port <port reflexive-address reported>
  ```

  Or skip the last hand-typed address in either flow: whoever
  received an invite answers it with a counterpart naming
  their own reflexive address under the same token, and hands
  that file back out of band:

  ```bash
  # reader side: answer the shelf's invite.json
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-invite <reader-reflexive-host:port> counterpart.json \
      --reply-to invite.json \
      --expect-inviter <shelf operator's curator key>
  # shelf side, inside the window: no peer address to type
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-serve --reader-invite counterpart.json \
      --expect-inviter <reader's curator key> \
      --local-port <port reflexive-address reported>
  # reader side, at roughly the same time: the original file
  .venv/bin/python -m cypherlibrary.cli --data ./shelf \
      punch-sync --invite invite.json \
      --expect-inviter <shelf operator's curator key> \
      --local-port <port reflexive-address reported>
  ```

  The received invite is verified before anything is written
  (an expired, altered, or oversized one writes nothing, and
  the token is never printed); `--expect-inviter` says whose
  invite you mean to answer — a mismatch is refused before
  writing, and the flag without `--reply-to` is a usage
  error. The counterpart never outlives the invite it
  answers: by default it expires when that invite does, and
  `--minutes` reaching past the remaining window is refused
  rather than silently capped, so ask for a fresh invite if
  you need longer. You already held the token by holding the
  received file, so a counterpart grants no new power — but
  it is another bearer copy of that token until expiry, so
  hand it back the same careful way, out of band — or use a
  rendezvous server (below) and skip the file delivery;
  symmetric or carrier-grade NAT may still fail, a relay
  remains the fallback, and the token is not encryption.

  The invite is signed by the shelf's curator key, expires
  (at most 24 hours; expired or altered invites are refused
  before anything is sent), and is written owner-only because
  it is a bearer secret until it expires — treat it like a
  password, never publish it, and have the reader check it
  first with `punch-invite-check` (above): it verifies the
  signature and window and prints the inviter pseudonym and
  full key, address, and time remaining while dialing and
  resolving nothing and opening or creating no shelf, and
  `--expect-inviter` (full key or its first 8+ hex characters)
  refuses a mismatch instead of reporting the invite as ok —
  anyone can sign an invite with their own key, so the
  signature alone does not say the inviter is the operator
  meant. Pass the same `--expect-inviter` to
  `punch-sync --invite invite.json` as well: it enforces the
  expectation at dial time and refuses a mismatch before any
  datagram, so forgetting the separate check cannot silently
  dial an unexpected inviter (a malformed expectation, or the
  flag without `--invite`, is a usage error before the file
  is read). The mirror expectation rides
  `punch-serve --reader-invite reader-invite.json
  --expect-inviter <reader key>`: a mismatch is refused
  before any socket or datagram, a malformed expectation or
  the flag without `--reader-invite` (beside a hand-typed
  peer or your own `--invite`, where there is no reader
  inviter) is a usage error before the file is read, and the
  expected key must be learned out of band — anyone can sign
  an invite. Giving a
  peer address or `--token` alongside `--invite`, or a peer
  address, `--token`, or `--invite` alongside
  `--reader-invite`, is refused rather than overriding the
  signed file; so are `--invite`, `--token`, or
  `--expect-inviter` alongside `punch-sync --own-invite`
  (your own invite carries the token, and there is no
  inviter to expect) and `--own-invite` without the serving
  shelf's host:port — both usage errors before the file is
  read. Or deliver the invite through a rendezvous/signaling
  server instead of out of band: someone reachable runs
  `rendezvous-serve` (HTTPS with `--tls-cert/--tls-key` when
  the path should not see the metadata); the shelf posts its
  signed presence with `rendezvous-announce <server>
  <shelf-reflexive-host:port> --minutes 60` — opt-in, and
  public to anyone who knows the shelf's curator key and asks
  that server, which also learns that the key announced, when,
  and from where; a reader who knows the key runs
  `rendezvous-introduce <server> <shelf-key>
  <reader-reflexive-host:port> own-invite.json`, which verifies
  the presence, writes their own invite owner-only, and posts
  it sealed to the shelf (the server holds only ciphertext and
  cannot read the token, reader address, or reader key); the
  shelf runs `rendezvous-fetch <server>`, proving its key with
  a fresh signed proof, and each verified reader invite is
  written owner-only for `punch-serve --reader-invite
  <fetched-file> --expect-inviter <reader key>`, while the
  reader runs `punch-sync --own-invite own-invite.json
  <shelf address the introduce command printed>`. Fetching
  consumes the introductions, anyone can introduce themselves
  to an announced shelf (check the reader key before
  punching), the server can withhold presences/introductions
  or replay a presence inside its window but cannot forge or
  read either, and it forgets everything on restart. Either
  way both sides must be present together inside the window; nothing stays alive
  past the window (`--seconds`, default 300 serving / 120
  syncing); symmetric or carrier-grade NAT may still fail; the
  path is not anonymity and the token is not encryption —
  catalog and chunks are readable on the path. For a shelf
  peers can dial any time, `map-port` or a relay is still the
  path. While a mapping
  lasts anyone on the internet can reach the sync port; the lease
  expires on its own (re-run `map-port` to renew), and UPnP,
  NAT-PMP, and PCP are unauthenticated — any LAN device can ask the
  router to open ports — so disable them and forward by hand
  if that is not
  acceptable on your network.
- Anonymity transport: `sync <url> --proxy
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
  publishes where the shelf lives, and the anonymity is whatever
  the proxy network itself provides. The same `--proxy` flag on
  `fetch-list` builds a starter shelf without telling every
  collection your address (`.onion` collections included; the
  private-address refusal still applies), and on `check-address`
  it is how a `.onion` shelf is checked at all. A peer address
  with an IPv6 zone (`fe80::1%eth0`) is refused through a proxy:
  the zone names your link, not the proxy's, so it cannot mean
  the same shelf there.
- Encrypted serving: `serve --host 0.0.0.0 --tls-cert cert.pem
  --tls-key key.pem` serves over HTTPS (TLS 1.2+), so the catalog
  and chunks are not readable on the path; announce the `https://`
  address. With a certificate for your name from a public
  authority, peers need nothing extra. A home shelf can use a
  self-signed certificate instead: share the certificate file with
  the peers who should trust it (through a channel you already
  trust — the pin is only as good as that handoff) and they sync
  with `sync https://host:8788 --tls-ca cert.pem`, trusting only
  that anchor. The private key stays on your machine; bad
  certificate material refuses to serve rather than falling back
  to plain HTTP, and plain HTTP beyond loopback warns. TLS hides
  content, not that two addresses talked. No certificate at all?
  `serve --host 0.0.0.0 --tls-auto --tls-name <the name or public
  IP peers will dial>` generates a self-signed one for you (needs
  the `openssl` command), keeps it in `tls/` inside the data
  directory with the key owner-only, reuses it on every later
  serve, and prints the certificate path plus its SHA-256
  fingerprint. On every later serve the pair is re-checked before
  reuse: the names you pass with `--tls-name` must be covered by
  exact certificate entries (a similar name or address does not
  count; another spelling of the same IP address does), and key
  and folder permissions loosened since generation are tightened
  back to owner-only. Send peers the certificate file (`tls/cert.pem`)
  through a channel you already trust — or read them the
  fingerprint to check the file they received — and they sync
  with `--tls-ca`. If the certificate expires (about 27 months) or
  your public name changes, serve refuses and says so: delete the
  `tls/` folder, serve with `--tls-auto` again, and share the new
  certificate file so peers can re-pin. The `tls/` folder is not
  part of a shelf backup, so a restored shelf generates a fresh
  certificate and peers re-pin it.
- Policy filters asserted metadata except for curator/collection
  filters, as above. A known spammer can be blocked with
  `trust block <curator-key>` (the full 64-hex key `search` and the
  reader's curator page show; `trust list` / `trust unblock` manage
  it, and `trust list` pages like `list`, 100 by default with
  `--limit 0` for all remaining blocked keys): their records and collections are refused at sync and bundle
  import and purged from this shelf, while works already pinned
  stay until you `unpin` them. `trust export <file>` publishes
  your list as a signed file other operators may adopt; `trust
  import <file>` previews someone else's (publisher, how many keys
  are new) and blocks nothing until `--apply`, skipping your own
  key and the publisher's. Adopt only lists from publishers whose
  judgement you trust — the signature proves who published it, not
  that its entries deserve blocking. Blocking is per-key — a
  spammer can mint a new key. Fresh keys are rate-limited instead:
  one sync admits at most 256 curator keys your shelf has never
  seen and 10,000 newly accepted records/collections from them
  (`--max-new-curators-per-sync` /
  `--max-new-curator-items-per-sync` before the command; 0 = known
  curators only, -1 = no limit). Curators you already hold
  material from, name in the policy, or follow/pledge are exempt
  from that budget, but no curator is uncapped: every key, known
  or not, may add at most 10,000 newly accepted
  records/collections in one sync
  (`--max-items-per-curator-per-sync`; 0 = no new items from any
  curator, -1 = no limit), so one known key cannot dump a whole
  catalog on your shelf in a single round. Excess from either
  budget is deferred and counted in the sync report
  (`deferred_new_curator_items`, `deferred_curator_items`) — not
  stored, not fetched. If a sync defers material you expected (a
  large catalog you trust), sync again to admit the next slice or
  raise the budget; if it defers material you did not expect, do
  not just re-sync — each sync admits another slice, so block or
  lower the budget first. Importing a catalog bundle is not
  budgeted: that is your explicit act, not a peer answering.
  Download size is budgeted separately: one sync fetches at most
  2 GiB of new chunk bytes by default
  (`--max-fetch-mb-per-sync` before the command; 0 = catalog
  only, -1 = no limit), however many works it admits. A work
  whose missing chunks would exceed the remaining budget is
  deferred whole — record kept, nothing fetched, counted as
  `deferred_fetch_works` — while smaller works still arrive, and
  the next sync fetches the next slice. A single work larger
  than the budget waits until you raise it; to bound total disk
  use over time, set `--max-storage-mb` as well.
- `sync-known` orders peers by local reputation: what this shelf
  itself observed at each address (catalog ok/failed, verified
  and corrupt chunks). Better peers are dialed first, each peer
  at its best-known address, and an address that has failed three
  or more times in a row is skipped for a bounded backoff (a
  minute doubling to at most an hour) instead of costing a full
  timeout every round. `reputation list` (or bare `reputation`)
  shows the scores one page at a time like `list` (100 by
  default, `--limit 0` for all remaining entries),
  `reputation reset [address]` forgets them, and
  `sync-known --force` dials through backoff. Reputation is
  never shared with anyone and never replaces verification — a
  good score only means being asked first.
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
  revoke it outright. `key status` shows one key; `key list`
  shows what this shelf has learned, one page at a time
  (`--limit`/`--offset`, `--limit 0` for all remaining).
  Whoever holds a key can revoke or rotate it,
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
