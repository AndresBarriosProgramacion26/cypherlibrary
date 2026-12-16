# Human-use acceptance run — 2026-12-16

First full acceptance run on a clean clone of `origin/main`
(`d955b02`), following only the README instructions, on a Linux VM
(Python 3.12.3). This records what was actually done and observed —
including friction — not a claim about other machines or people.

## Steps and evidence

1. **Install from zero (README path).** `python3 -m venv .venv`,
   `pip install -r requirements.txt`, `pip install .`, then
   `cypherlibrary --version` → `cypherlibrary 0.1.0`. Works, but it
   is a terminal-and-venv install. The zero-cost native package
   path (unsigned `.deb` plus published checksum) is exercised in
   the second run below; a signed installer or package-index
   release is optional post-v1.0 polish, not a v1.0 gate.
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

- The venv/pip path is a terminal install; the unsigned `.deb`
  plus checksum path below is the zero-cost native install. A
  signed installer or package-index release is optional post-v1.0
  polish, not a v1.0 gate and not a pending decision.
- This run used a small TXT work on one VM (two shelves, loopback
  HTTP). Cheap-Android and offline device-to-device behaviour are
  not proven on physical hardware; they are honest post-v1.0
  limits, with emulation and responsive/offline design as the
  v1.0 evidence. Large EPUB/PDF reading comfort remains part of
  the final acceptance.
- Classics tooling exists (`commons classics`, `--check`,
  `--publish`); no classics are bundled, and a shelf curates only
  copies its operator supplies and checks.
- Independent security review remains post-1.0, as documented.

## Second run — zero-cost native package install (2026-12-16)

Built from the current tree with `scripts/build_deb.py build`,
verified with `scripts/build_deb.py verify` against its published
SHA-256 checksum file (`OK: cypherlibrary 0.1.0, 6 installed
files match md5sums`), installed for real with `dpkg -i`, and
removed afterwards with `dpkg -r`. The installed `cypherlibrary`
command (not a checkout, not a venv) then ran the human flow:
added a public-domain *Dom Casmurro* text fixture to a fresh
shelf, found it by search, served the origin shelf, synced a
fresh second shelf over HTTP (1 record, 1 work, 1 chunk,
0 rejected), switched the origin off, and on the second shelf
searched, retrieved 176 verified bytes byte-identical to the
original, and opened the browser reader, which listed the work
with the origin gone. The desktop entry and
`cypherlibrary-reader` launcher were present after install.

Honest limits: the package is unsigned, so the checksum proves
integrity against the published hash, not who built it; Python
3.10+ is a declared dependency, not bundled; this proves the
Debian-family install path on this VM, not every platform.

## Executable final-acceptance harness

`scripts/final_acceptance.py` (standard library only) turns the
human-use acceptance above into a repeatable run. It installs from
zero into a temporary venv, opens the reader on an empty shelf
(first-run guidance, startup URL line, port-in-use message without a
traceback, dark/gold/serif theme markers in the served CSS), adds a
short original work to shelf A, searches and reads it in the browser
reader, syncs a separate node B from A, switches A off, and confirms
B still serves the work byte-identical and hash-verifiable. Each step
prints PASS/FAIL/SKIP with evidence; the exit code is 0 only when no
step fails.

```sh
python3 scripts/final_acceptance.py               # full run, installs
python3 scripts/final_acceptance.py --skip-install  # fast rehearsal
python3 scripts/final_acceptance.py --keep          # keep the temp dir
```

A `--skip-install` run is a rehearsal, never the verdict. The harness
reports evidence; it does not declare v1.0 done. The final verdict
belongs to a human/coordinator reviewing this report together with
the adversarial pass and the hidden rigorous-client checks.
