# Human-use acceptance run — 2026-12-16

First full acceptance run on a clean clone of `origin/main`
(`d955b02`), following only the README instructions, on a Linux VM
(Python 3.12.3). This records what was actually done and observed —
including friction — not a claim about other machines or people.

## Steps and evidence

1. **Install from zero (README path).** `python3 -m venv .venv`,
   `pip install -r requirements.txt`, `pip install .`, then
   `cypherlibrary --version` → `cypherlibrary 0.1.0`. Works, but it
   is a terminal-and-venv install: a non-technical person still
   needs a signed installer or package-index release, which the
   README already states does not exist yet. This is the largest
   remaining friction for the "reader a non-technical person can
   install" roadmap item.
2. **End-to-end demo.** `scripts/demo.py` → `DEMO PASSED`: work
   replicated to 3 shelves, origin offline, reader retrieved the
   verified work, late-joining node served it, tampered chunk
   rejected.
3. **Add a work as a person would.** Added a public-domain text
   (Machado de Assis, *Dom Casmurro*, 1899) to a fresh shelf;
   curator identity created automatically; work ID
   `cl1-979dac9b…` (the SHA-256 of the file, confirmed with
   `sha256sum`).
4. **Search locally.** `search "casmurro"` found it with author,
   year, format and "held here".
5. **Replicate to a second node.** Served the origin shelf with
   `scripts/run_node.py`, synced a fresh second shelf over HTTP:
   1 record, 1 work, 1 chunk, 0 rejected.
6. **Origin off.** Killed the origin node process. On the second
   shelf: search still found the work, and `get` wrote
   "85 verified bytes"; the recovered file is byte-identical to
   the original (`diff` clean).
7. **Read in the browser reader.** Started `read` on the second
   shelf; the local page served the catalog including
   *Dom Casmurro* — readable with the origin gone.

## Verdict

The core promise passes end to end on this machine: install,
add, catalogue, replicate, origin off, still searchable,
retrievable byte-identical and hash-verified, and readable in
the local reader.

## Honest remaining friction / blockers to v1.0

- Install is still venv/pip in a terminal; no signed installer or
  package-index release (maintainer certificate decision pending,
  already documented). A truly non-technical install is not yet
  proven.
- This run used a small TXT work on one VM (two shelves, loopback
  HTTP). Cheap-Android, offline device-to-device, and large
  EPUB/PDF reading by a non-technical person remain unproven.
- The curated public-domain classics collection (starter-commons
  item) is still open; the bundled seed is not that collection.
- Independent security review remains post-1.0, as documented.
