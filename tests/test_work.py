import pytest

from cypherlibrary.work import (
    IntegrityError,
    Manifest,
    assemble_work,
    merkle_root,
    sha256_hex,
    split_work,
    work_id_for,
)

DATA = b"The quick brown fox jumps over the lazy dog. " * 40


def test_work_id_is_content_addressed():
    assert work_id_for(DATA) == f"cl1-{sha256_hex(DATA)}"
    assert work_id_for(DATA) == work_id_for(bytes(DATA))
    assert work_id_for(DATA) != work_id_for(DATA + b"!")


def test_split_and_assemble_roundtrip():
    manifest, chunks = split_work(DATA, chunk_size=64)
    assert manifest.size == len(DATA)
    assert manifest.chunk_count == (len(DATA) + 63) // 64
    assert assemble_work(manifest, chunks) == DATA


def test_empty_work():
    manifest, chunks = split_work(b"")
    assert manifest.chunk_count == 0
    assert manifest.merkle_root == sha256_hex(b"")
    assert assemble_work(manifest, chunks) == b""


def test_exact_chunk_boundary():
    data = b"x" * 128
    manifest, chunks = split_work(data, chunk_size=64)
    assert manifest.chunk_count == 2
    assert assemble_work(manifest, chunks) == data


def test_identical_chunks_stored_once():
    data = b"a" * 64 + b"a" * 64 + b"b" * 64
    manifest, chunks = split_work(data, chunk_size=64)
    assert manifest.chunk_count == 3
    assert len(chunks) == 2  # deduplication inside the work
    assert assemble_work(manifest, chunks) == data


def test_tampered_chunk_rejected():
    manifest, chunks = split_work(DATA, chunk_size=64)
    cid = manifest.chunk_ids[0]
    chunks[cid] = b"forged" + chunks[cid][6:]
    with pytest.raises(IntegrityError):
        assemble_work(manifest, chunks)


def test_missing_chunk_rejected():
    manifest, chunks = split_work(DATA, chunk_size=64)
    del chunks[manifest.chunk_ids[-1]]
    with pytest.raises(IntegrityError):
        assemble_work(manifest, chunks)


def test_manifest_dict_roundtrip_and_merkle_check():
    manifest, _ = split_work(DATA, chunk_size=64)
    restored = Manifest.from_dict(manifest.to_dict())
    assert restored == manifest
    forged = manifest.to_dict()
    forged["merkle_root"] = "0" * 64
    with pytest.raises(IntegrityError):
        Manifest.from_dict(forged)


def test_merkle_root_changes_with_any_chunk():
    ids = [sha256_hex(bytes([i])) for i in range(5)]
    root = merkle_root(ids)
    changed = ids.copy()
    changed[3] = sha256_hex(b"different")
    assert merkle_root(changed) != root
    assert merkle_root(ids) == root  # deterministic


def test_bad_chunk_size():
    with pytest.raises(ValueError):
        split_work(DATA, chunk_size=0)
