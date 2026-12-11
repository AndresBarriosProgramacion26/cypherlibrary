from cypherlibrary import Identity, Node
from cypherlibrary.catalog import CatalogRecord, Collection, record_for_work
from cypherlibrary.work import split_work

DATA = b"An original short document about preserving documents." * 10


def make_record(identity=None, **overrides):
    identity = identity or Identity.generate()
    manifest, _ = split_work(DATA, chunk_size=128)
    kwargs = dict(
        title="On Preservation",
        author="A. Writer",
        year=2026,
        language="en",
        edition="1st",
        isbn="9780000000000",
        license="Free to copy",
        provenance="Author's own copy",
        tags=["preservation"],
        format="txt",
    )
    kwargs.update(overrides)
    return identity, record_for_work(manifest, identity, **kwargs)


def test_record_signs_and_verifies():
    identity, record = make_record()
    assert record.verify()
    assert record.curator == identity.public_key_hex
    assert record.curator_pseudonym == identity.pseudonym
    assert record.record_id.startswith("cl1rec-")
    assert record.merkle_root and record.chunk_count > 1


def test_tampered_record_fails_verification():
    _, record = make_record()
    record.title = "A Different Title Entirely"
    assert not record.verify()


def test_record_dict_roundtrip():
    _, record = make_record()
    restored = CatalogRecord.from_dict(record.to_dict())
    assert restored == record
    assert restored.verify()
    assert restored.record_id == record.record_id


def test_unsigned_record_rejected_by_node():
    _, record = make_record()
    record.signature = ""
    node = Node("shelf")
    assert node.add_record(record) is False
    assert node.records == {}


def test_two_curators_can_describe_same_work():
    _, first = make_record()
    _, second = make_record(title="On Preservation (corrected metadata)")
    assert first.work_id == second.work_id
    assert first.record_id != second.record_id
    node = Node("shelf")
    assert node.add_record(first) and node.add_record(second)
    assert len(node.records_for(first.work_id)) == 2


def test_collection_signs_verifies_and_replicates():
    identity, record = make_record()
    collection = Collection(name="Start here", work_ids=[record.work_id])
    collection.sign_with(identity)
    assert collection.verify()
    assert collection.collection_id.startswith("cl1col-")
    restored = Collection.from_dict(collection.to_dict())
    assert restored.verify() and restored.collection_id == collection.collection_id
    collection.work_ids.append("cl1-" + "0" * 64)
    assert not collection.verify()  # edited after signing


def test_edition_linking():
    identity = Identity.generate()
    node = Node("shelf")
    first = node.add_work(b"first edition text", identity, title="The Work", edition="1911")
    second = node.add_work(
        b"second edition text, revised", identity,
        title="The Work", edition="1923", edition_of=first.work_id,
    )
    assert first.work_id != second.work_id
    linked_from_first = node.editions_of(first.work_id)
    assert [r.work_id for r in linked_from_first] == [second.work_id]
    linked_from_second = node.editions_of(second.work_id)
    assert [r.work_id for r in linked_from_second] == [first.work_id]


def test_identity_pseudonym_is_stable_and_key_derived():
    identity = Identity.from_seed(b"\x01" * 32)
    again = Identity.from_private_hex(identity.private_key_hex)
    assert again.pseudonym == identity.pseudonym
    assert identity.pseudonym.startswith("curator-")
    assert Identity.generate().pseudonym != identity.pseudonym
