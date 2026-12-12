# CypherLibrary Roadmap

Percentages measure distance to **v1.0 as complete software**
(redefined 2026-12-12): everything a volunteer needs to run a
shelf and a reader needs to read, built and tested. A *living
network* — many independent volunteers, an independent security
review, a starter commons preserved by enough shelves — is the
post-1.0 goal below; software alone cannot produce it, so it no
longer sets the percentage. Current estimate: **~28%** (seed,
adversarial ingest hardening, first discovery slice, first reader
slice).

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
  CLI so known peers actually get used. Still missing: NAT
  traversal, directory import/export in the CLI, and real volunteers
  announcing — proven between test nodes, not a living network.
- [~] A reader: browse/search the local catalog, follow curators and
  collections, open TXT/MD in place, hand PDF/EPUB to local readers,
  offline shelf of pinned works. First slice done (2026-12-12): local
  web reader (`read` CLI, loopback by default, DNS-rebinding guard,
  untrusted metadata escaped) with shelf/search/work/collection/
  curator pages, TXT/MD in place, verified downloads, and honest
  catalog-only state. Still missing: reading progress/bookmarks,
  in-place PDF/EPUB, an installable app a non-technical person uses.
- [ ] Resumable, chunk-level fetching from multiple peers at once;
  fetch only missing chunks.
- [ ] Catalog import/export (bulk records from existing public-domain
  and open-access collections) and metadata extraction helpers for
  EPUB/PDF title pages.
- [ ] Node operator guide: pinning policies by subject/language/
  collection, disk budgets, pruning unpinned chunks.

## v0.3 — Harden and widen (~80%)

- [ ] Anonymity transport option for nodes and readers; encrypted
  peer links by default.
- [ ] Full-text search over locally held works; richer catalog search
  (facets, year ranges, language filters).
- [ ] Replication health: how many independent nodes hold each work,
  "adopt an orphan" prompts for works with few copies, preservation
  pledges per collection.
- [ ] Spam resistance: local curator trust lists, record filtering,
  rate limits for sync peers.
- [ ] Signed collection updates (versioned collections with history),
  curator key rotation.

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
