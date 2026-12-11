# Good First Issues

Small, self-contained pieces of work that genuinely move the library
forward. Each one should land with tests (for code) or a clear
before/after (for docs).

## Code

1. **EPUB/PDF metadata hints.** When adding a work, try to pre-fill
   title/author from the file's own metadata and let the curator
   confirm. Keep the parser dependency-free or justify the dependency.
2. **Chunk pruning.** A node command that deletes chunks for works no
   longer pinned, reporting bytes reclaimed.
3. **Search facets.** Filter local search by language, format, and
   year range from the CLI (`--language pt --format pdf --after 1900`).
4. **Multi-peer fetch.** When syncing, fetch missing chunks from
   whichever of several peers has them; verify as today.
5. **Collection export/import.** A collection as a single signed JSON
   file that can travel by any channel and be imported into a node.
6. **Disk budget policy.** `accept_work` helper that pins until a
   configured byte budget, preferring followed collections.

## Library work (no code required)

7. **A starter collection.** Curate 20 public-domain works on one
   theme with careful records (rights and provenance filled in
   honestly) and publish the collection file.
8. **Translation.** Translate `README.md` or `docs/MANIFESTO.md` into
   a new language, keeping the honest-limit section intact.
9. **Operator diary.** Run a node for a week, sync with a friend, and
   write up what confused you. That write-up becomes the operator
   guide.
10. **Cataloguing guide.** A short guide for curators: how to fill
    each record field, how to state provenance, how to link editions.
