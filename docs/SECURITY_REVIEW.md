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

- The reference implementation in `cypherlibrary/` (Python 3.10+,
  standard library plus the dependencies in `requirements.txt`).
- The wire/file formats in [SPEC.md](SPEC.md): works and chunks,
  signed catalog records and collections, peer announcements and
  directories, catalog bundles, starter-commons packages, fetch
  lists, signed blocklists, key statements, holder statements,
  backups.
- Every path that parses bytes from someone else: peer sync (HTTP,
  optionally TLS or a SOCKS5 proxy), bundle/commons/directory/
  blocklist/fetch-list import, EPUB/PDF metadata and in-place text
  and image extraction, backup restore, and the local reader serving
  untrusted catalog metadata.
- Operator actions that change network exposure: `serve`,
  `announce`, `map-port`/`unmap-port` (UPnP, NAT-PMP, PCP).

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
| Catalog records, collections, key statements, peer announcements, holder statements, and blocklists are accepted only with a valid signature and structurally sane fields (types/bounds checked before the signature); a blocked or revoked curator's material is refused and purged | `test_catalog.py`, `test_collections.py`, `test_keystatements.py`, `test_trust.py`, `test_shared_blocklist.py`, `test_holders.py` |
| Hostile files (bundles, commons packages, directories, fetch lists, backups) are size/count-capped before parsing, verified entry by entry, and import dials, pins, and fetches nothing beyond what the command states | `test_bundle.py`, `test_commons.py`, `test_commons_hardening.py`, `test_directory.py`, `test_fetchlist.py`, `test_backup.py`, `test_backup_hardening.py` |
| Hostile EPUB/PDF bytes are parsed under byte/text/count caps, DTDs and archive escapes are refused, nothing is extracted to disk, and extracted text/images are escaped or magic-checked before the reader serves them | `test_metadata.py`, `test_pdf_metadata.py`, `test_epub_text.py`, `test_pdf_text.py`, `test_epub_images.py`, `test_pdf_images.py`, `test_reader.py` |
| Garbage input ends in the documented refusal, never an unhandled crash: coverage-guided mutation fuzzing of every hostile-input parser and of signed-object verification | `test_fuzz_parsers.py`, `scripts/fuzz_parsers.py` |
| JSON nested past 100 levels is refused at every ingest site (peer answers, bundles, commons, directories, fetch lists, blocklists, backup manifests, relay bodies/answers, probe, PCP state, `relay.json`, state files) as that surface's named refusal, never a parser or canonicalisation `RecursionError`; `relay.json` is size-capped before parsing | `test_json_nesting_hardening.py`, `test_statefile_hardening.py`, `test_commons_hardening.py`, `test_reading_hardening.py`, `test_directory.py` |
| Learning an address never dials it; syncing known peers refuses loopback/private/reserved literal addresses by default, including through a proxy; a dead proxy never falls back to a direct connection | `test_peers.py`, `test_socks.py`, `test_proxy_fetch_check.py`, `test_reachability.py` |
| Serving is rate-limited per client and globally, handler concurrency is capped, and plain HTTP beyond loopback warns; TLS material that is unusable refuses to serve instead of falling back, self-signed reuse judges SAN coverage by exact entry and re-tightens loosened key permissions, and the fingerprint read is bounded to a regular file | `test_ratelimit.py`, `test_tls.py`, `test_tls_auto.py`, `test_tls_hardening.py` |
| Port mapping is an explicit operator action with a bounded lease and unprivileged ports only; gateway replies are believed only when they match the request (address, nonce/echoed fields), and a mapping is never stolen | `test_portmap.py`, `test_natpmp.py`, `test_pcp.py` |
| Local state that fails to parse fails closed where reverting would widen trust (policy, trust list, key statements, pledges), and derived data (full-text index, reading state, reputation) is never signed, synced, or bundled | `test_policy.py`, `test_pledges.py`, `test_reading.py`, `test_reading_hardening.py`, `test_statefile_hardening.py`, `test_fulltext_index.py`, `test_reputation.py`, `test_reputation_holdings_hardening.py` |
| Bad days are rehearsed, not assumed: shelf audit/repair, backup/restore with hash verification (future-dated manifests refused before extraction, private files owner-only, mid-backup symlink swaps abort, entry cap read from the zip tail before parsing), and mass-node-loss / key-compromise drills with structured step results | `test_doctor.py`, `test_repair.py`, `test_backup.py`, `test_backup_hardening.py`, `test_drill.py` |

## Reproduce the checks

```sh
.venv/bin/python -m pytest -q            # full test suite
.venv/bin/python scripts/demo.py          # end-to-end core promise
.venv/bin/python scripts/fuzz_parsers.py  # deterministic mutation fuzz
.venv/bin/python -m cypherlibrary drill   # bad-days rehearsal
```

The fuzzer is deterministic (`--seed`, `--iterations`): the same
seed always produces the same mutations, so any failure reproduces
exactly and prints the offending sample. The byte parsers are fuzzed
coverage-guided: a mutant that reaches a package line no earlier
input for that parser reached is kept in that parser's corpus
(capped at 256 kept inputs) and mutated further, sometimes spliced
with another kept input, and the run reports the package lines
reached and the corpus size. Coverage is line coverage of this
package only, measured in-process — no branch or native coverage —
and it proves parsers refuse garbage without crashing, not that
they are correct. Its first run (2026-12-12)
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
- One NAT can be traversed (UPnP/NAT-PMP/PCP); there is no hole
  punching. A shelf carrier-grade NAT defeats can serve through
  a token-gated relay (`relay.py`, `tests/test_relay.py`): the
  relay sees and can withhold what it carries, but forged answers
  fail signature/hash verification at the peer, peer paths are
  allowlisted and rate-limited, handler threads and socket
  inactivity are bounded, hostile field types are refused, and a
  shelf id is derived from its secret and cannot be claimed
  with another secret after an idle prune or relay restart
  (atomically written,
  owner-only `relay.json`).
- The reader extracts EPUB/PDF text and raster images under caps;
  it is not a layout engine, and PDF JPEG 2000/JBIG2
  images are not decoded (CCITT fax scanned pages and
  one-bit image-mask stencils are, under the same caps; a
  stencil's fill colour is not recovered).
- Backups are unencrypted; a backup containing keys is as sensitive
  as the keys. Manifest hashes prove consistency, not authenticity.
- Record dates are signer-asserted, so rotation cannot stop a
  backdated forgery from a leaked key; revocation is the compromise
  tool, and shelves that never meet the statement never learn it.

## Reporting a finding

Open an issue on the public repository describing the invariant
violated and the smallest input that violates it, or — for a finding
that would put volunteers at risk if published immediately — say so
in the issue title without the details and wait for a reply before
posting them. A reproducer against the fuzzer's seed/iteration
format is especially welcome.
