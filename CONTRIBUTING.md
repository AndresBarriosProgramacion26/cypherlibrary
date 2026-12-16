# Contributing to CypherLibrary

This project needs two kinds of people in roughly equal measure:
people who build protocols, and people who know books. If you can
catalogue, translate, curate a collection worth preserving, or explain
to a librarian why a shelf matters, you are as needed as any coder.

## Ground rules

- **Honesty over hype.** Claims in docs and code must match what the
  code does, with the limits stated where a reader will see them. A
  preservation tool that overclaims will be trusted with something
  irreplaceable and fail silently.
- **No centre sneaks back in.** Features that quietly require a
  central server, registry, or account need a very strong argument
  and a design where the centre is optional and replaceable.
- **Volunteers stay sovereign.** A node chooses what it hosts. Nothing
  may force a node to store or serve a work.
- **Verify, don't trust.** Anything arriving from a peer — records,
  collections, manifests, chunks — is verified before it is stored.

## Working on the code

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests/ -v
.venv/bin/python scripts/demo.py
```

- Python 3.10+, standard library first. The one runtime dependency is
  the Ed25519 library pinned in `requirements.txt`; adding another
  needs justification. (The single-file `cypherlibrary.pyz` runs
  without it via the standard-library-only fallback in
  `cypherlibrary/_ed25519.py`; the native library is preferred
  whenever installed.)
- Every behaviour change comes with a test. The demo must keep
  proving the core promise: replicate, lose the origin, retrieve
  verified, refuse a forgery.
- Keep the protocol spec (`docs/SPEC.md`) in step with the code in
  the same change.

## Working on the library

- Curate collections of public-domain and openly licensed works, with
  careful records: correct metadata and honest rights and provenance
  fields are real contributions, not paperwork.
- Translate the README and manifesto. A library for everyone should
  not speak one language.
- Improve the operator guide from real experience running a node:
  what filled your disk, what confused you, what you wished existed.

## Proposing bigger changes

Open a discussion describing the problem before the solution, the
threat or need it answers, and what it costs in complexity or
centralisation. Roadmap items in `ROADMAP.md` are the current shared
picture; argue with them there first.
