import pytest

from cypherlibrary import Identity, IntegrityError, Node, serve_in_thread

DATA = b"A document worth keeping, copied many times over. " * 30


def seeded_node(name="origin"):
    node = Node(name)
    record = node.add_work(
        DATA, Identity.generate(), title="Worth Keeping", author="A. Writer",
        language="en", tags=["preservation"], format="txt", chunk_size=128,
    )
    return node, record


def test_add_and_get_roundtrip():
    node, record = seeded_node()
    assert node.has_work(record.work_id)
    assert node.get_work(record.work_id) == DATA


def test_deduplication_by_hash():
    node, record = seeded_node()
    chunks_before = len(node.chunks)
    again = node.add_work(DATA, Identity.generate(), title="Worth Keeping", chunk_size=128)
    assert again.work_id == record.work_id
    assert len(node.chunks) == chunks_before  # no duplicate chunks stored
    assert node.stats()["works_pinned"] == 1


def test_replication_and_origin_offline():
    origin, record = seeded_node()
    shelves = [Node(f"shelf-{i}") for i in range(3)]
    for shelf in shelves:
        report = shelf.sync_from(origin)
        assert report["works"] == 1 and report["records"] == 1
    del origin  # origin goes offline
    for shelf in shelves:
        assert shelf.get_work(record.work_id) == DATA


def test_late_joiner_syncs_from_survivor():
    origin, record = seeded_node()
    survivor = Node("survivor")
    survivor.sync_from(origin)
    del origin
    late = Node("late")
    late.sync_from(survivor)
    assert late.get_work(record.work_id) == DATA


def test_sync_with_is_bidirectional_union():
    left, left_record = seeded_node("left")
    right = Node("right")
    right_record = right.add_work(b"another work entirely", Identity.generate(), title="Other")
    left.sync_with(right)
    assert left.has_work(right_record.work_id)
    assert right.has_work(left_record.work_id)


def test_pinning_policy_keeps_catalog_but_not_chunks():
    origin, record = seeded_node()
    picky = Node("picky", accept_work=lambda rec: "preservation" not in rec.tags)
    report = picky.sync_from(origin)
    assert report["records"] == 1  # catalog replicated
    assert not picky.has_work(record.work_id)  # chunks not pinned
    assert picky.search("worth keeping")  # still findable locally
    with pytest.raises(KeyError):
        picky.get_work(record.work_id)


def test_tampered_chunk_on_node_rejected():
    node, record = seeded_node()
    cid = next(iter(node.chunks))
    node.chunks[cid] = b"quietly substituted pages"
    with pytest.raises(IntegrityError):
        node.get_work(record.work_id)


def test_forged_record_refused_during_sync():
    origin, record = seeded_node()
    forged = origin.records[record.record_id]
    forged.title = "Forged Title"  # signature no longer matches
    shelf = Node("shelf")
    report = shelf.sync_from(origin)
    assert report["rejected"] >= 1
    assert shelf.records == {}


def test_persistence_roundtrip(tmp_path):
    node = Node("disk-shelf", path=tmp_path / "shelf")
    identity = Identity.generate()
    record = node.add_work(DATA, identity, title="Worth Keeping", chunk_size=128)
    node.publish_collection(identity, "Keepers", [record.work_id])
    reopened = Node("disk-shelf", path=tmp_path / "shelf")
    assert reopened.get_work(record.work_id) == DATA
    assert record.record_id in reopened.records
    assert len(reopened.collections) == 1
    assert record.work_id in reopened.pinned


def test_http_sync_between_nodes():
    origin, record = seeded_node()
    server, url = serve_in_thread(origin)
    try:
        shelf = Node("http-shelf")
        report = shelf.sync_from_url(url)
        assert report["works"] == 1
        assert shelf.get_work(record.work_id) == DATA
    finally:
        server.shutdown()
        server.server_close()
