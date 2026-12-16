# CypherLibrary (LIV) — site

**Livros livres, guardados por todos.**

This folder is the static site for CypherLibrary (LIV). It went
live when v1.0 closed: the final human-use acceptance passed, the
adversarial pass and the hidden-client personas were recorded, and
the flaws they found were fixed and re-verified. The published copy
is the root of the orphan `gh-pages` branch; this folder is its
source.

## What is here

- `index.html` — the whole page: one file, inline styles, system
  serif type, deep dark background with antique gold. No external
  fonts, scripts, images, trackers, or network requests of any kind,
  so it stays light on a cheap phone and works from a local copy.
- `classics.json` — the classics shelf as data: the same 17 works
  (13 classics, one in five tomes) as `classics-fetch-list.json` in
  the repository root, with source addresses omitted so the page
  loads nothing external. License and provenance for each copy live
  in that fetch list and in `cypherlibrary/classics.py`.
- `books/` — the 17 public-domain works themselves, one file per
  work, byte-identical to the sha256 pins in `classics.json`. Each
  shelf card links to its file, so a visitor can open or download
  the book straight from the page.
- `.nojekyll` — tells the hosting Pages feature to serve the files
  exactly as they are.

The page states its limits plainly: "uncensorable" is a direction,
not a spell — if no node keeps a work, it disappears. The browser
section describes the planned WebRTC light node as planned; this
page itself connects to no peer — the books download from it as
plain files.

## Publish steps (done at v1.0; repeat to update)

1. Confirm v1.0 is complete and the final acceptance run passed
   (install from zero, use as a non-technical reader, second node,
   origin switched off, work still readable and hash-verifiable).
2. Merge this folder into the main branch and push it.
3. Publish the contents of this folder at the root of the orphan
   `gh-pages` branch and point Pages at it ("deploy from a branch":
   branch `gh-pages`, folder `/`). Branch deploys only accept the
   root or `/docs` as the source folder, so `site/` itself cannot
   be the source; `gh-pages` carries exactly these files.
4. Wait for the first deploy, then open the published address and
   check, on a narrow phone-sized viewport as well as a desktop:
   the slogan reads exactly "Livros livres, guardados por todos.",
   the shelf shows 13 classics / 17 works, and the page makes no
   external requests.
5. Announce the address only after that check passes.

If the classics list changes before publishing, update
`classics-fetch-list.json` first, then mirror the change here —
`tests/test_site_ready.py` fails when the counts drift apart.
