"""End-to-end demo: the core promise in one run.

1. A curator adds a work to one volunteer node.
2. The work replicates to three nodes (gossip sync).
3. The origin node goes offline.
4. A reader still retrieves the intact, verified work from a survivor.
5. A late-joining node that never saw the origin serves the work.
6. A tampered chunk is rejected — the reader is never handed a forgery.

The demo text below was written for this demo. Run:
    .venv/bin/python scripts/demo.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary import Identity, IntegrityError, Node

DEMO_TEXT = """\
The Lighthouse Keeper's Catalogue

Every library begins as an act of stubbornness. Someone decides that a
text matters enough to copy, and copying is the oldest answer to fire.

The keeper in this story kept no building. She kept a list: titles,
authors, and the fingerprint of every work, so that any copy, found
anywhere, could be checked against the list and known to be true.
Travellers carried pages between harbours. No harbour held everything,
yet nothing on the list was ever lost, because the list itself was
everywhere and the pages were in more hands than any storm could reach.

When the lighthouse finally went dark, the catalogue did not. It had
already left. That is the whole design: a library is not a place.
It is a promise that copies exist, and a way to prove they are real.
""".encode("utf-8")


def main() -> int:
    print("CypherLibrary demo — a library no one can burn\n")

    curator = Identity.generate()
    origin = Node("origin-shelf")
    record = origin.add_work(
        DEMO_TEXT,
        curator,
        title="The Lighthouse Keeper's Catalogue",
        author="Demo Author",
        year=2026,
        language="en",
        license="Original demo text, free to copy",
        provenance="Written for the CypherLibrary demo",
        tags=["demo", "preservation", "libraries"],
        format="txt",
        chunk_size=256,  # small chunks so the demo exercises chunking
    )
    collection = origin.publish_collection(
        curator, "Start here", [record.work_id], "Works every new shelf should keep."
    )
    print(f"1. Curator {curator.pseudonym} added the work to {origin.name}")
    print(f"   work ID {record.work_id}")
    print(f"   {record.size} bytes, {record.chunk_count} chunks, signed record + collection")

    shelves = [Node(f"shelf-{i}") for i in range(1, 4)]
    for shelf in shelves:
        report = shelf.sync_from(origin)
        print(f"2. {shelf.name} synced from origin: {report}")
    assert all(shelf.has_work(record.work_id) for shelf in shelves)

    print("3. Origin node goes offline (and the curator with it).")
    del origin

    found = shelves[0].search("lighthouse catalogue")
    assert found and found[0].work_id == record.work_id
    data = shelves[0].get_work(record.work_id)
    assert data == DEMO_TEXT
    print(f"4. Reader searched shelf-1 locally, retrieved {len(data)} bytes,")
    print("   every chunk hash and the content ID verified. Intact.")

    late = Node("late-shelf")
    late.sync_from(shelves[2])
    assert late.get_work(record.work_id) == DEMO_TEXT
    assert collection.collection_id in late.collections
    print("5. A late-joining node that never saw the origin synced from")
    print("   shelf-3 and now serves the work and the collection.")

    victim = Node("victim-shelf")
    victim.sync_from(shelves[1])
    some_chunk = next(iter(victim.chunks))
    victim.chunks[some_chunk] = b"forged pages, quietly substituted"
    try:
        victim.get_work(record.work_id)
    except IntegrityError as error:
        print(f"6. Tampered chunk rejected: {error}")
    else:
        print("6. ERROR: tampered copy was accepted!")
        return 1

    print("\nDEMO PASSED")
    print("The work outlived its origin node, and a forgery was refused.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
