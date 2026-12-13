"""The bundled starter commons: a small collection that exists.

The commons tooling could package, verify, and adopt a curated
collection, but no collection shipped with the software, so a new
shelf started empty and a volunteer had nothing concrete to pin,
read, or hand to the next person. This module bundles that first
collection: a few short works written for CypherLibrary (LIV)
itself, dedicated to the public domain in the text of each work,
with provenance stated in every signed record.

Honest limits, stated plainly: these are seed works, not a great
library. They exist so a fresh shelf is not empty, the reader has
something real to open, and the commons handoff can be rehearsed
end to end with works whose rights need no one's permission. A
curated collection of public-domain classics is still future work;
nothing here pretends otherwise, and no copyrighted text is
bundled.

``seed_starter`` is idempotent: running it again adds no duplicate
records and publishes no new collection version when the current
collection already lists exactly the bundled works. If the
operator's own earlier starter collection lists different works
(an older software version's seed, or a hand edit), seeding signs
the next version of that same series rather than a second series
with the same name. Signing happens with the operator's curator
key, because a collection is a curator's signed claim; the works'
bytes are the bundled ones, identical on every shelf, so work IDs
match across shelves and deduplication just works.
"""

from __future__ import annotations

from dataclasses import dataclass

from .work import split_work

STARTER_COLLECTION_NAME = "CypherLibrary Starter Commons"
STARTER_DESCRIPTION = (
    "Seed works written for CypherLibrary (LIV) and dedicated to "
    "the public domain: why copies keep a library alive, how to "
    "run a shelf, and a short story to read first. A starting "
    "point to pin and hand on, not a great library yet."
)
STARTER_LICENSE = "CC0 1.0 (public domain dedication, stated in the work)"
STARTER_PROVENANCE = (
    "Written for the CypherLibrary starter commons and bundled "
    "with the software (cypherlibrary/starter.py); no third-party "
    "text is included."
)
STARTER_AUTHOR = "CypherLibrary starter commons"

_DEDICATION_EN = (
    "\n\n---\n"
    "Rights: this work was written for the CypherLibrary starter "
    "commons and is dedicated to the public domain under CC0 1.0. "
    "Copy it, translate it, print it, pin it on a shelf: no "
    "permission is needed and none can be withdrawn.\n"
)
_DEDICATION_PT = (
    "\n\n---\n"
    "Direitos: esta obra foi escrita para a coleção inicial da "
    "CypherLibrary e é dedicada ao domínio público sob CC0 1.0. "
    "Copie, traduza, imprima, guarde numa prateleira: nenhuma "
    "permissão é necessária e nenhuma pode ser retirada.\n"
)


@dataclass(frozen=True)
class StarterWork:
    title: str
    language: str
    tags: tuple[str, ...]
    text: str

    @property
    def data(self) -> bytes:
        return self.text.encode("utf-8")


STARTER_WORKS: tuple[StarterWork, ...] = (
    StarterWork(
        title="Why Copies Keep a Library Alive",
        language="en",
        tags=("preservation", "libraries", "starter-commons"),
        text=(
            "Why Copies Keep a Library Alive\n\n"
            "A library that exists in one place can be closed in one "
            "place. A fire, a flood, a budget cut, a court order, a "
            "change of management: any of these can take a single "
            "collection off the shelf, and if that shelf was the "
            "only one, the works on it are gone for everyone.\n\n"
            "Copies change the arithmetic. When a work lives on a "
            "hundred independent shelves, in a hundred homes and "
            "schools and small towns, removing it means finding "
            "every shelf and persuading every keeper. No single "
            "decision can do that quietly. Preservation stops being "
            "a promise made by one institution and becomes a fact "
            "maintained by many hands.\n\n"
            "That is the whole idea of this library. Each work is "
            "identified by the hash of its bytes, so any copy can be "
            "checked against the name it claims. Catalog records "
            "are signed by the curator who asserts them, so claims "
            "have an author. Volunteers pin the works and "
            "collections they choose to keep, and readers search a "
            "catalog replicated from shelf to shelf. There is no "
            "central switch, because there is no center.\n\n"
            "The honest limit matters as much as the idea: a work "
            "nobody keeps disappears. Copies are not magic; they "
            "are decisions, renewed by whoever runs a shelf. This "
            "small collection is one such decision, made once and "
            "handed to you. Keep it, add the works your community "
            "cannot afford to lose, and hand it on."
            + _DEDICATION_EN
        ),
    ),
    StarterWork(
        title="Running a Shelf: A Short Guide for Volunteers",
        language="en",
        tags=("guide", "volunteers", "starter-commons"),
        text=(
            "Running a Shelf: A Short Guide for Volunteers\n\n"
            "A shelf is a folder on a computer you control. It "
            "holds the works you have chosen to keep, the catalog "
            "records that describe them, and the collections you "
            "follow. You decide what it pins; nobody else can add "
            "to it or delete from it.\n\n"
            "Three habits keep a shelf healthy. First, set a "
            "pinning policy and a disk budget you can live with, so "
            "the shelf never surprises you. Second, sync from "
            "shelves you have reason to trust, and remember that "
            "catalog claims are only as honest as the curator who "
            "signed them. Third, check the replication health of "
            "the works you care about: a work down to its last "
            "known copy is a work asking for one more keeper.\n\n"
            "Back the shelf up before the bad day, not after it. "
            "Run the integrity audit now and then; it re-reads "
            "every held work and checks it against its hash, so "
            "silent damage is found while another shelf can still "
            "repair it. If a curator key is ever compromised, the "
            "signed revocation is the tool that kills it on every "
            "shelf the statement reaches.\n\n"
            "You do not need permission to start, and you do not "
            "need to keep everything. Keep what you would grieve "
            "to lose. A thousand shelves each keeping a little, "
            "chosen freely, is a library no one can burn."
            + _DEDICATION_EN
        ),
    ),
    StarterWork(
        title="Por que cópias mantêm uma biblioteca viva",
        language="pt",
        tags=("preservação", "bibliotecas", "coleção-inicial"),
        text=(
            "Por que cópias mantêm uma biblioteca viva\n\n"
            "Uma biblioteca que existe em um só lugar pode ser "
            "fechada em um só lugar. Um incêndio, uma enchente, um "
            "corte de verba, uma ordem judicial, uma troca de "
            "direção: qualquer um desses fatos pode tirar uma "
            "coleção da prateleira, e se aquela era a única "
            "prateleira, as obras dela se perdem para todo mundo.\n\n"
            "Cópias mudam a conta. Quando uma obra vive em cem "
            "prateleiras independentes, em cem casas, escolas e "
            "cidades pequenas, removê-la significa encontrar cada "
            "prateleira e convencer cada guardião. Nenhuma decisão "
            "sozinha faz isso em silêncio. A preservação deixa de "
            "ser uma promessa de uma instituição e vira um fato "
            "mantido por muitas mãos.\n\n"
            "Essa é a ideia inteira desta biblioteca. Cada obra é "
            "identificada pelo hash dos seus bytes, então qualquer "
            "cópia pode ser conferida. Os registros do catálogo são "
            "assinados por quem os afirma, então cada afirmação tem "
            "um autor. Voluntários guardam as obras e coleções que "
            "escolhem, e leitores buscam num catálogo replicado de "
            "prateleira em prateleira. Não há botão central, porque "
            "não há centro.\n\n"
            "O limite honesto importa tanto quanto a ideia: uma "
            "obra que ninguém guarda desaparece. Cópias não são "
            "mágica; são decisões, renovadas por quem mantém uma "
            "prateleira. Esta pequena coleção é uma dessas "
            "decisões, tomada uma vez e entregue a você. Guarde-a, "
            "some as obras que a sua comunidade não pode perder, e "
            "passe adiante."
            + _DEDICATION_PT
        ),
    ),
    StarterWork(
        title="The Shelf at the End of the Street",
        language="en",
        tags=("fiction", "short-story", "starter-commons"),
        text=(
            "The Shelf at the End of the Street\n\n"
            "When the town library closed for repairs, nobody said "
            "how long the repairs would take. The notice on the "
            "door said \"temporarily\", which in that town meant "
            "until further notice, and further notice had a way of "
            "never arriving.\n\n"
            "Marta, who repaired bicycles two doors down, put a "
            "wooden shelf outside her shop and wrote on a card: "
            "\"Books that live here. Take one, bring one, or just "
            "read standing up.\" The first week it held eleven "
            "books, three of them cookbooks. The second week it "
            "held forty, because everyone had a book at home they "
            "had meant to give away for years.\n\n"
            "The shelf had no librarian, so it developed habits "
            "instead. Whoever took the last copy of anything "
            "wrote the title on the card, and within a month "
            "someone's copy from an attic would appear. A retired "
            "teacher catalogued the whole thing in a notebook, "
            "then the notebook itself was copied by a student who "
            "said, reasonably, that a list of books should not "
            "exist in only one place.\n\n"
            "The library eventually reopened, with new paint and "
            "shorter hours. The shelf stayed. It was not better "
            "than the library; it was smaller, damper, and short "
            "on encyclopedias. But it had learned the one lesson "
            "the big building kept forgetting: a collection "
            "survives not because it is guarded, but because it is "
            "copied, carried, and kept in more hands than anyone "
            "can count."
            + _DEDICATION_EN
        ),
    ),
)


def seed_starter(node, identity) -> dict:
    """Pin the bundled starter works and publish their collection.

    Returns a report: works added vs already recorded by this
    curator, the collection (new, updated, or already current),
    and its follow ID. Idempotent; signs nothing new on a re-run
    that finds everything already in place.
    """
    work_ids: list[str] = []
    added = 0
    already = 0
    own_records = {
        (record.work_id, record.title)
        for record in node.records.values()
        if record.curator == identity.public_key_hex
    }
    for work in STARTER_WORKS:
        manifest, _ = split_work(work.data)
        work_ids.append(manifest.work_id)
        if (manifest.work_id, work.title) in own_records and (
            node.has_work(manifest.work_id)
        ):
            already += 1
            continue
        node.add_work(
            work.data,
            identity,
            title=work.title,
            author=STARTER_AUTHOR,
            language=work.language,
            format="txt",
            license=STARTER_LICENSE,
            provenance=STARTER_PROVENANCE,
            tags=list(work.tags),
        )
        added += 1

    existing = [
        collection
        for collection in node.current_collections()
        if collection.curator == identity.public_key_hex
        and collection.name == STARTER_COLLECTION_NAME
    ]
    if existing and set(existing[0].work_ids) == set(work_ids):
        collection = existing[0]
        action = "already-current"
    elif existing:
        collection = node.update_collection(
            identity,
            existing[0].collection_id,
            work_ids=work_ids,
            description=STARTER_DESCRIPTION,
        )
        action = "updated"
    else:
        collection = node.publish_collection(
            identity,
            STARTER_COLLECTION_NAME,
            work_ids,
            description=STARTER_DESCRIPTION,
        )
        action = "published"

    return {
        "works": len(work_ids),
        "added": added,
        "already": already,
        "total_bytes": sum(len(work.data) for work in STARTER_WORKS),
        "collection_action": action,
        "collection_id": collection.collection_id,
        "follow_id": collection.follow_id,
        "name": collection.name,
    }
