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

## Ways to help without writing code

- **Run a shelf.** Install LIV from the site
  (<https://scorpioncodebr.github.io/cypherlibrary/>), optionally
  switch the network on (off by default), and keep copies of works
  you care about. Report what confused you — that report is a
  contribution.
- **Test the Windows installer** on a real Windows machine, following
  only the site's instructions, and open an issue with your Windows
  version and the exact step where you got stuck (screenshots help).
  Note: the installer is not code-signed yet, so a SmartScreen
  warning is expected; the site publishes the SHA-256.
- **Add a public-domain work.** Use the "public-domain work" issue
  template: title, author, year, language, where the file came from,
  and why you believe it is public domain (or openly licensed) where
  you are. Honest provenance matters more than quantity. Never add a
  work you do not have the right to share.
- **Translate.** README, site text, or reader interface strings.
  Keep the honest-limit wording intact in every language.
- **Improve help text and docs** from real use: if a sentence made
  you stop and think, it will stop the next person too.
- **Review security.** Read `docs/THREAT_MODEL.md` and
  `docs/SECURITY_REVIEW.md`, run the checks they describe, and report
  anything that breaks an invariant. No independent review has
  happened yet; careful outside eyes are genuinely wanted.

## Running the tests

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests/ -v          # full suite
.venv/bin/python -m pytest tests/test_reader.py -v   # one file, while iterating
.venv/bin/python scripts/demo.py              # end-to-end demo of the core promise
```

A change is ready when the full suite passes and, for behaviour
changes, a new or updated test covers the change. Small, focused
pull requests are easier to review than large ones; if you are unsure
whether an idea fits, open an issue or discussion first. There is no
formal mentorship programme — issues labelled `good first issue` are
written to be self-contained, with a clear definition of done.
