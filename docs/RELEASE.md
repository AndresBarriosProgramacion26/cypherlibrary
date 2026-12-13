# Building and verifying a release

There is no signed installer or package-index release yet, and Python
3.10+ is still required. What exists is a reproducible source archive:
the same tree always builds byte-identical output, so anyone can check
that a downloaded archive is exactly what a checkout produces.

## Build

```bash
.venv/bin/python -m pytest tests/ -q        # must pass first
.venv/bin/python scripts/build_release.py build . dist
```

This writes `dist/cypherlibrary-<version>.tar.gz` and
`dist/cypherlibrary-<version>.tar.gz.sha256`. The archive is built
from an allowlist only (project documents, `cypherlibrary/`, `docs/`,
`scripts/`, `tests/`, packaging metadata) — shelf data, keys, caches,
and virtualenvs cannot enter it, a symlinked allowlisted file refuses
the build, and an existing archive is never overwritten. Inside the
archive, `SHA256SUMS` lists every file with its SHA-256.

## Verify a download

```bash
.venv/bin/python scripts/build_release.py verify \
    cypherlibrary-<version>.tar.gz cypherlibrary-<version>.tar.gz.sha256
```

Verification treats the archive as hostile input: size and member
caps, regular files only under one `cypherlibrary-<version>/` prefix,
no traversal or duplicate names, and every file must match the
manifest — an unlisted extra file fails verification. To check the
archive against source instead, rebuild it from a checkout of the same
version and compare the SHA-256: reproducible means identical bytes.

## Signing (operator step, not automated)

An unsigned checksum proves the archive matches its manifest, not who
built it. Before publishing, the maintainer signs the `.sha256` file
with a key kept outside this repository and publishes the signature and
the public key fingerprint alongside it. No signing key, and no
automation that holds one, belongs in this tree; that is deliberate,
so a compromised checkout cannot mint a "signed" release.

## Still missing

A signed installer a non-technical person can use without Python, and
a package-index release. This document and tooling are the verifiable
step before those, not a substitute for them.
