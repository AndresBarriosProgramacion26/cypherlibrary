"""Key-file adversarial hardening.

A shelf directory travels in backups and copied folders, so
``curator.key``/``node.key`` arrive as hostile input. Before this
slice the CLI created a key with ``write_text`` then ``chmod``: a
dangling symlink planted at ``curator.key`` received the fresh
secret at its target, the secret sat at the umask's mode until the
chmod landed (and forever if the chmod failed silently), two
racing first runs could overwrite each other's key, and reading an
existing key followed symlinks and read unbounded (a FIFO would
block forever). Doctor skipped a dangling link entirely, so the
planted link was invisible until it was used.
"""

from __future__ import annotations

import os
import stat
import threading

import pytest

from cypherlibrary.cli import main
from cypherlibrary.doctor import audit_shelf
from cypherlibrary.identity import (
    Identity,
    KeyFileError,
    load_identity_file,
    load_or_create_identity_file,
)

posix_only = pytest.mark.skipif(os.name != "posix", reason="POSIX modes/links")


def test_absent_key_loads_as_none(tmp_path):
    assert load_identity_file(tmp_path / "curator.key") is None


def test_created_key_is_owner_only_even_under_permissive_umask(tmp_path):
    key_file = tmp_path / "shelf" / "curator.key"
    old_umask = os.umask(0)
    try:
        identity, created = load_or_create_identity_file(key_file)
    finally:
        os.umask(old_umask)
    assert created
    assert key_file.read_text().strip() == identity.private_key_hex
    if os.name == "posix":
        assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    again, created_again = load_or_create_identity_file(key_file)
    assert not created_again
    assert again.public_key_hex == identity.public_key_hex
    # No temporary file is left behind.
    assert [p.name for p in key_file.parent.iterdir()] == ["curator.key"]


@posix_only
def test_dangling_symlink_receives_nothing(tmp_path):
    target = tmp_path / "victim.txt"
    key_file = tmp_path / "curator.key"
    key_file.symlink_to(target)
    with pytest.raises(KeyFileError, match="symbolic link"):
        load_or_create_identity_file(key_file)
    assert not target.exists()
    assert key_file.is_symlink()


@posix_only
def test_symlink_to_existing_file_is_refused_untouched(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("important\n")
    key_file = tmp_path / "curator.key"
    key_file.symlink_to(victim)
    with pytest.raises(KeyFileError, match="symbolic link"):
        load_or_create_identity_file(key_file)
    assert victim.read_text() == "important\n"


@posix_only
def test_symlink_to_a_valid_key_is_not_followed(tmp_path):
    elsewhere = tmp_path / "elsewhere.key"
    planted = Identity.generate()
    elsewhere.write_text(planted.private_key_hex + "\n")
    key_file = tmp_path / "curator.key"
    key_file.symlink_to(elsewhere)
    with pytest.raises(KeyFileError, match="symbolic link"):
        load_identity_file(key_file)


@posix_only
def test_fifo_key_file_is_refused_not_read(tmp_path):
    key_file = tmp_path / "curator.key"
    os.mkfifo(key_file)
    with pytest.raises(KeyFileError, match="not a regular file"):
        load_identity_file(key_file)


def test_oversized_and_malformed_keys_are_refused_unmodified(tmp_path):
    key_file = tmp_path / "curator.key"
    key_file.write_text("a" * 100_000)
    with pytest.raises(KeyFileError, match="far larger than a key"):
        load_or_create_identity_file(key_file)
    assert key_file.stat().st_size == 100_000

    key_file.write_text("not a key\n")
    with pytest.raises(KeyFileError, match="does not hold a usable"):
        load_or_create_identity_file(key_file)
    # A damaged key is never silently replaced by a fresh pseudonym.
    assert key_file.read_text() == "not a key\n"


def test_directory_at_key_path_is_refused(tmp_path):
    key_file = tmp_path / "curator.key"
    key_file.mkdir()
    with pytest.raises(KeyFileError, match="not a regular file"):
        load_or_create_identity_file(key_file)


@posix_only
def test_world_readable_existing_key_is_tightened_on_load(tmp_path):
    identity = Identity.generate()
    key_file = tmp_path / "curator.key"
    key_file.write_text(identity.private_key_hex + "\n")
    key_file.chmod(0o644)
    loaded = load_identity_file(key_file)
    assert loaded.public_key_hex == identity.public_key_hex
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600


@posix_only
def test_doctor_reports_dangling_link_and_does_not_tighten(tmp_path):
    identity = Identity.generate()
    key_file = tmp_path / "curator.key"
    key_file.write_text(identity.private_key_hex + "\n")
    key_file.chmod(0o644)
    (tmp_path / "node.key").symlink_to(tmp_path / "nowhere.key")
    report = audit_shelf(tmp_path)
    key_findings = [f for f in report.findings if f.check == "key-file"]
    assert any("node.key" in f.message for f in key_findings)
    assert any("curator.key" in f.message for f in key_findings)
    # Diagnosis reports the loose mode; it does not quietly fix it.
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o644


def test_racing_first_runs_mint_one_key(tmp_path):
    key_file = tmp_path / "curator.key"
    results = []

    def race():
        results.append(load_or_create_identity_file(key_file))

    threads = [threading.Thread(target=race) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({identity.public_key_hex for identity, _ in results}) == 1
    assert sum(1 for _, created in results if created) == 1


@posix_only
def test_cli_refuses_planted_link_instead_of_signing_with_it(tmp_path, capsys):
    target = tmp_path / "victim.txt"
    (tmp_path / "curator.key").symlink_to(target)
    book = tmp_path / "book.txt"
    book.write_text("words\n")
    with pytest.raises(SystemExit) as exit_info:
        main(["--data", str(tmp_path), "add", str(book),
              "--title", "T", "--author", "A", "--license", "CC0"])
    assert exit_info.value.code == 1
    assert "cannot use curator.key" in capsys.readouterr().err
    assert not target.exists()


def test_cli_key_status_and_collection_update_refuse_bad_key(
        tmp_path, capsys):
    (tmp_path / "curator.key").write_text("junk\n")
    assert main(["--data", str(tmp_path), "key", "status"]) == 1
    assert "cannot read curator.key" in capsys.readouterr().err
    # Previously this path raised a traceback on a malformed key.
    assert main(["--data", str(tmp_path), "collection", "update",
                 "cl1col-x", "--name", "New"]) == 1
    assert "cannot read curator.key" in capsys.readouterr().err
