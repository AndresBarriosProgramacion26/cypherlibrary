# Threat Model — honest limits included

CypherLibrary resists the removal of works by removing the single
points where removal is usually applied. It does not make works
immortal, readers invisible, or volunteers untouchable. This document
says plainly which is which.

## What it resists

- **Single-server takedown.** There is no central server holding the
  collection. Seizing or switching off one node removes one shelf.
- **Account bans.** There are no accounts. A curator is a local key;
  nobody can revoke it, because nobody issued it.
- **Silent alteration.** Works are named by their hash and every chunk
  is verified. A node serving substituted pages is detected by the
  reader's own software, not by trusting the node.
- **Forged catalog entries.** Records and collections are signed. A
  forged or edited record fails verification and is refused during
  sync.
- **Search delisting.** Search runs over each node's local catalog
  copy. There is no search index to quietly edit for everyone.
- **Origin disappearance.** Once replicated, a work no longer needs
  its origin node or its curator to exist. The demo proves this.

## What it does not resist (v0.1, and some of it ever)

- **Universal deletion.** If every node that pinned a work deletes it
  or goes offline, the work is gone. "Uncensorable" means no single
  actor can erase a work that volunteers keep copying — not that
  copies exist by magic. Preservation still requires people.
- **A determined censor with local power.** A state can block peer
  traffic, seize a volunteer's machine, or punish hosting within its
  reach. Distribution across many jurisdictions raises the cost; it
  does not repeal physics or law where a volunteer lives.
- **Traffic observation.** v0.1 sync is plain HTTP between known
  peers. An observer can see which nodes talk and, on an unencrypted
  link, what they fetch. Anonymity transport is a roadmap item; until
  then, do not treat this as an anonymity tool.
- **Metadata lies.** Signatures prove who signed a record, not that
  its claims are true. A curator can mislabel a work's author, year,
  license, or provenance. The defence is pluralism: competing records,
  followed curators, and reader judgement — not protocol magic.
- **Spam and flooding.** Anyone can publish records and collections.
  Ingest caps bound each record, collection, manifest, and HTTP
  response, a work is pinned only after its assembled bytes verify,
  and a node can set a disk budget (`max_storage_bytes`) — see
  `ADVERSARIAL_REVIEW.md`. But there are still no rate limits,
  reputation, or curator trust lists: a peer can offer many
  individually valid records, and the default policy pins everything
  offered. Pin selectively.
- **Discovery abuse.** Peer announcements are self-signed and
  expiring, replay cannot roll a peer back to a stale address, and
  syncing from known peers refuses non-public literal addresses by
  default so an announcement cannot probe a volunteer's local
  network. But announcements are cheap to mint (Sybil shelves can
  flood peer lists up to the known-peer cap), a public hostname that
  resolves to a private address is not detected, and announcing
  publishes where a shelf lives — use the separate node key, and do
  not announce if being findable is itself the risk.
- **Reader exposure.** The local reader serves full held works, not
  just the catalog. It binds loopback by default and refuses
  non-loopback `Host` headers there (DNS-rebinding guard), escapes
  untrusted catalog metadata, and downloads are attachments with
  `nosniff`, so a hostile record or a disguised-HTML work does not
  execute in the reader's origin. But binding it beyond loopback
  (`read --host 0.0.0.0`) publishes the shelf to the network with no
  authentication — that is the operator's explicit choice, and
  `serve` is the peer-facing surface.
- **Key loss and key theft.** Lose a curator key and the pseudonym is
  unrecoverable. Steal it and the thief publishes as that curator.
  Guard `curator.key` like a diary key.
- **Copyright and other law.** The protocol carries a rights field
  and lets each node choose what it hosts, but it does not decide what
  anyone may lawfully copy or distribute. Volunteers are responsible
  for what their shelf holds under the law that applies to them. The
  design goal is preservation without a central kill switch — it is
  not a legal opinion and not a shield.

## Design stance

Every limit above is stated in the open because a preservation tool
that overclaims will eventually be trusted with something irreplaceable
and fail silently. The honest promise is narrower and stronger: *no
single removal works, every copy can be verified, and keeping a work
alive is as simple as one volunteer deciding to.*
