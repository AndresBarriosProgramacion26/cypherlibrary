# Security

CypherLibrary's security promise is narrow and specific: works are
verified by hash, catalog records and collections are verified by
signature, and no single node is load-bearing. The threat model in
[docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) states what is *not*
protected — read it before trusting this software with anything
sensitive. Sync is plain HTTP between known peers unless the serving
shelf presents a certificate (`serve --tls-cert/--tls-key` or
`serve --tls-auto`) or the dialing side routes through a SOCKS5
proxy; neither makes this an anonymity tool by itself.
[docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md) packages the
invariants claimed, where each is tested, and how to reproduce the
checks, including the deterministic parser fuzzer
(`scripts/fuzz_parsers.py`).

## Reporting a vulnerability

If you find a way to make a node accept a forged record, collection,
manifest, or chunk; to make a reader accept altered bytes as a genuine
work; or to crash or fill the disk of a node from a peer connection,
please report it privately to the maintainers through the project's
usual contact channel before publishing details, so a fix can ship
first. Include a minimal reproduction: the smallest record, chunk, or
request that triggers it.

## For node operators

- Your `curator.key` file is your publishing identity. Anyone holding
  it can sign records and collections as you. Keep it private, back it
  up somewhere safe, and never sync it to a peer.
- Pin selectively. The default policy accepts every work a peer
  offers; on a public node, prefer a policy by subject, language, or
  followed collection, and watch your disk.
- You are responsible for what your node hosts under the law that
  applies to you. The rights field in catalog records is a curator's
  claim, not a guarantee.
