"""Operator control: pinning policy, unpin/prune, declined list.

The volunteer running the CLI used to pin everything offered,
forever, with no way to bound a shelf or prune it. These tests pin
down the replacement: a persisted policy sync obeys, an unpin that
actually frees bytes and is not undone by the next sync, and
fail-closed handling of a corrupt operator file.
"""

import pytest

from cypherlibrary import Identity, Node, PinPolicy
from cypherlibrary.cli import main as cli_main


def origin_with_two():
    origin = Node("origin")
    identity = Identity.generate()
    pt = origin.add_work(
        b"historia do brasil " * 40, identity, title="Historia",
        language="pt", tags=["history"], format="pdf", chunk_size=128,
    )
    en = origin.add_work(
        b"cooking recipes " * 40, identity, title="Recipes",
        language="en", tags=["cooking"], format="epub", chunk_size=128,
    )
    return origin, identity, pt, en


def test_policy_matches_each_dimension():
    origin, identity, pt, _en = origin_with_two()
    assert PinPolicy().matches(pt)
    assert PinPolicy(languages=["PT"]).matches(pt)  # case-insensitive
    assert not PinPolicy(languages=["en"]).matches(pt)
    assert PinPolicy(tags=["History"]).matches(pt)
    assert not PinPolicy(tags=["cooking"]).matches(pt)
    assert PinPolicy(formats=[".PDF"]).matches(pt)  # leading dot ignored
    assert not PinPolicy(formats=["epub"]).matches(pt)
    assert PinPolicy(curators=[identity.public_key_hex]).matches(pt)
    assert not PinPolicy(curators=[Identity.generate().public_key_hex]).matches(pt)
    assert PinPolicy(max_work_bytes=pt.size).matches(pt)
    assert not PinPolicy(max_work_bytes=pt.size - 1).matches(pt)
    # Every non-empty dimension must pass.
    assert not PinPolicy(languages=["pt"], tags=["cooking"]).matches(pt)
    # Collections are checked by the node, which owns them.
    policy = PinPolicy(collections=["cl1col-" + "0" * 64])
    assert not policy.matches(pt)
    assert policy.matches(pt, in_selected_collection=True)


def test_policy_from_dict_refuses_malformed():
    assert PinPolicy.from_dict({"languages": ["pt"]}).languages == {"pt"}
    with pytest.raises(ValueError):
        PinPolicy.from_dict({"language": ["pt"]})  # unknown field
    with pytest.raises(ValueError):
        PinPolicy.from_dict({"languages": "pt"})  # not a list
    with pytest.raises(ValueError):
        PinPolicy.from_dict({"languages": [42]})
    with pytest.raises(ValueError):
        PinPolicy.from_dict({"max_work_bytes": -1})
    with pytest.raises(ValueError):
        PinPolicy(languages=[f"l{i}" for i in range(300)])


def test_sync_pins_only_what_policy_accepts():
    origin, _identity, pt, en = origin_with_two()
    shelf = Node("shelf", pin_policy=PinPolicy(languages=["pt"], tags=["history"]))
    shelf.sync_from(origin)
    assert shelf.has_work(pt.work_id)
    assert not shelf.has_work(en.work_id)
    # The catalog still replicates in full: knowing is not keeping.
    assert shelf.search("Recipes")


def test_curator_filter_cannot_be_faked_by_asserted_tags():
    origin, identity, pt, _en = origin_with_two()
    # A spammer labels a work with the right language and tag.
    spammer = Node("spammer")
    spam = spammer.add_work(
        b"spam " * 40, Identity.generate(), title="Historia (spam)",
        language="pt", tags=["history"], format="pdf", chunk_size=128,
    )
    shelf = Node("shelf", pin_policy=PinPolicy(
        languages=["pt"], tags=["history"],
        curators=[identity.public_key_hex],
    ))
    shelf.sync_from(origin)
    shelf.sync_from(spammer)
    assert shelf.has_work(pt.work_id)
    assert not shelf.has_work(spam.work_id)


def test_collection_policy_pins_only_listed_works():
    origin, identity, pt, en = origin_with_two()
    collection = origin.publish_collection(identity, "Keep these", [pt.work_id])
    shelf = Node("shelf", pin_policy=PinPolicy(
        collections=[collection.collection_id]
    ))
    shelf.sync_from(origin)
    assert shelf.has_work(pt.work_id)
    assert not shelf.has_work(en.work_id)


def test_policy_and_declined_persist_across_restarts(tmp_path):
    origin, _identity, pt, en = origin_with_two()
    shelf = Node("shelf", path=tmp_path)
    shelf.set_pin_policy(PinPolicy(languages=["pt"]))
    shelf.sync_from(origin)
    assert shelf.has_work(pt.work_id) and not shelf.has_work(en.work_id)
    shelf.unpin(pt.work_id)

    reloaded = Node("shelf", path=tmp_path)
    assert reloaded.pin_policy == PinPolicy(languages=["pt"])
    assert pt.work_id in reloaded.declined
    reloaded.sync_from(origin)
    # Policy still excludes the English work; declined excludes the
    # Portuguese one the operator unpinned by hand.
    assert not reloaded.has_work(pt.work_id)
    assert not reloaded.has_work(en.work_id)


def test_corrupt_policy_file_fails_closed(tmp_path):
    (tmp_path / "policy.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="pinning policy"):
        Node("shelf", path=tmp_path)
    (tmp_path / "policy.json").write_text(
        '{"languages": ["pt"], "surprise": true}', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="pinning policy"):
        Node("shelf", path=tmp_path)


def test_unpin_prunes_bytes_keeps_catalog_and_shared_chunks():
    origin, identity, pt, _en = origin_with_two()
    # A second work sharing its first chunk with the first work.
    shared = origin.add_work(
        b"historia do brasil " * 40 + b"appendix", identity,
        title="Historia, appendix", language="pt", chunk_size=128,
    )
    shelf = Node("shelf")
    shelf.sync_from(origin)
    chunks_before = len(shelf.chunks)
    report = shelf.unpin(pt.work_id)
    assert report["was_pinned"] and report["bytes_freed"] > 0
    assert len(shelf.chunks) < chunks_before
    assert not shelf.has_work(pt.work_id)
    assert shelf.search("Historia")  # catalog record stays
    # The work sharing chunks is untouched and still verifies.
    assert shelf.get_work(shared.work_id).endswith(b"appendix")
    # Next sync does not quietly re-pin what the operator removed.
    shelf.sync_from(origin)
    assert not shelf.has_work(pt.work_id)
    # Allowing it again lets the next sync restore it.
    assert shelf.allow_work(pt.work_id)
    shelf.sync_from(origin)
    assert shelf.has_work(pt.work_id)
    assert not shelf.allow_work(pt.work_id)  # was not declined anymore


def test_narrowing_policy_never_deletes_pinned_works():
    origin, _identity, pt, en = origin_with_two()
    shelf = Node("shelf")
    shelf.sync_from(origin)
    shelf.set_pin_policy(PinPolicy(languages=["pt"]))
    assert shelf.has_work(pt.work_id) and shelf.has_work(en.work_id)


def test_add_work_by_hand_beats_policy_and_declined():
    shelf = Node("shelf", pin_policy=PinPolicy(languages=["pt"]))
    record = shelf.add_work(
        b"recipes " * 10, Identity.generate(), title="Recipes",
        language="en", chunk_size=64,
    )
    assert shelf.has_work(record.work_id)
    shelf.unpin(record.work_id)
    again = shelf.add_work(
        b"recipes " * 10, Identity.generate(), title="Recipes",
        language="en", chunk_size=64,
    )
    assert shelf.has_work(again.work_id)
    assert again.work_id not in shelf.declined


def test_cli_policy_unpin_allow_and_disk_budget(tmp_path, capsys):
    data_dir = str(tmp_path / "shelf")
    assert cli_main(["--data", data_dir, "policy", "show"]) == 0
    assert "pin everything" in capsys.readouterr().out
    assert cli_main([
        "--data", data_dir, "policy", "set",
        "--language", "pt", "--tag", "history", "--max-work-mb", "50",
    ]) == 0
    out = capsys.readouterr().out
    assert "languages=pt" in out and "tags=history" in out
    assert cli_main(["--data", data_dir, "policy", "show"]) == 0
    assert "languages=pt" in capsys.readouterr().out  # persisted

    source = tmp_path / "doc.txt"
    source.write_bytes(b"documento " * 100)
    assert cli_main([
        "--data", data_dir, "add", str(source), "--title", "Documento",
        "--language", "pt", "--tags", "history",
    ]) == 0
    work_id = Node(path=data_dir).search("Documento")[0].work_id
    assert cli_main(["--data", data_dir, "unpin", work_id]) == 0
    assert "freed" in capsys.readouterr().out
    assert not Node(path=data_dir).has_work(work_id)
    assert cli_main(["--data", data_dir, "allow", work_id]) == 0
    assert "may be pinned again" in capsys.readouterr().out
    assert cli_main(["--data", data_dir, "policy", "clear"]) == 0
    assert "pins everything" in capsys.readouterr().out
    # A non-positive disk budget is refused, not silently ignored.
    assert cli_main([
        "--data", data_dir, "--max-storage-mb", "0", "stats",
    ]) == 1
