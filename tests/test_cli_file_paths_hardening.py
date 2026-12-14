"""CLI file paths: output writes never follow a planted symlink,
and neither direction hangs on a FIFO or reads a device.

Reproduced before the fix: ``get --out`` and ``export-catalog``
used ``Path.write_bytes``, so a symlink planted at the output name
was followed and its target destroyed (a ``bundle.json`` link to
the curator key would erase the key), a FIFO at the output name
hung the command forever, and a directory raised a traceback.
The capped input reads (import-catalog, fetch-list, ...) opened
the named path plainly, so a FIFO there hung them too, and
``add`` read whatever it was pointed at without bound — a device
such as /dev/zero would be read without end.

Overwriting a plain regular file stays allowed: re-exporting
over last week's bundle is ordinary. A symlink to a regular file
is followed on input, where the operator named that file, but
what it points at must still be a regular file.
"""

import os

import pytest

from cypherlibrary.cli import main as cli_main

pytestmark = pytest.mark.skipif(
    not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs/symlinks")


def _shelf_with_work(tmp_path, capsys):
    source = tmp_path / "doc.txt"
    source.write_bytes(b"cli file path content")
    shelf = str(tmp_path / "shelf")
    assert cli_main(["--data", shelf, "add", str(source),
                     "--title", "Doc", "--license", "CC0"]) == 0
    out = capsys.readouterr().out
    work_id = next(line.split()[-1] for line in out.splitlines()
                   if "work ID" in line)
    return shelf, work_id


def test_get_refuses_symlink_and_victim_survives(tmp_path, capsys):
    shelf, work_id = _shelf_with_work(tmp_path, capsys)
    victim = tmp_path / "curator.key.copy"
    victim.write_text("SECRET-KEY-MATERIAL")
    out = tmp_path / "book.txt"
    out.symlink_to(victim)
    assert cli_main(["--data", shelf, "get", work_id,
                     "--out", str(out)]) == 1
    assert victim.read_text() == "SECRET-KEY-MATERIAL"
    assert "symbolic link" in capsys.readouterr().err


def test_get_refuses_dangling_symlink(tmp_path, capsys):
    shelf, work_id = _shelf_with_work(tmp_path, capsys)
    out = tmp_path / "book.txt"
    out.symlink_to(tmp_path / "nowhere.txt")
    assert cli_main(["--data", shelf, "get", work_id,
                     "--out", str(out)]) == 1
    assert not (tmp_path / "nowhere.txt").exists()


def test_get_refuses_fifo_and_directory(tmp_path, capsys):
    shelf, work_id = _shelf_with_work(tmp_path, capsys)
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    # Returns instead of hanging forever on the FIFO.
    assert cli_main(["--data", shelf, "get", work_id,
                     "--out", str(fifo)]) == 1
    folder = tmp_path / "folder"
    folder.mkdir()
    assert cli_main(["--data", shelf, "get", work_id,
                     "--out", str(folder)]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_get_overwrites_plain_regular_file(tmp_path, capsys):
    shelf, work_id = _shelf_with_work(tmp_path, capsys)
    out = tmp_path / "book.txt"
    out.write_bytes(b"older, longer contents that must go away")
    assert cli_main(["--data", shelf, "get", work_id,
                     "--out", str(out)]) == 0
    assert out.read_bytes() == b"cli file path content"


def test_export_catalog_refuses_symlink(tmp_path, capsys):
    shelf, _ = _shelf_with_work(tmp_path, capsys)
    victim = tmp_path / "victim"
    victim.write_text("IMPORTANT")
    bundle = tmp_path / "bundle.json"
    bundle.symlink_to(victim)
    assert cli_main(["--data", shelf, "export-catalog",
                     str(bundle)]) == 1
    assert victim.read_text() == "IMPORTANT"


def test_trust_export_refuses_symlink(tmp_path, capsys):
    shelf, _ = _shelf_with_work(tmp_path, capsys)
    victim = tmp_path / "victim"
    victim.write_text("IMPORTANT")
    blocklist = tmp_path / "blocklist.json"
    blocklist.symlink_to(victim)
    assert cli_main(["--data", shelf, "trust", "export",
                     str(blocklist)]) == 1
    assert victim.read_text() == "IMPORTANT"


def test_export_directory_refuses_fifo(tmp_path, capsys):
    shelf, _ = _shelf_with_work(tmp_path, capsys)
    assert cli_main(["--data", shelf, "announce",
                     "http://203.0.113.30:8788"]) == 0
    capsys.readouterr()
    fifo = tmp_path / "peers.json"
    os.mkfifo(fifo)
    assert cli_main(["--data", shelf, "export-directory",
                     str(fifo), "--include-own"]) == 1


@pytest.mark.parametrize("command", [
    ["import-catalog"],
    ["import-directory"],
    ["fetch-list"],
    ["trust", "import"],
    ["commons", "verify"],
    ["commons", "adopt"],
])
def test_input_commands_refuse_fifo(tmp_path, capsys, command):
    shelf, _ = _shelf_with_work(tmp_path, capsys)
    fifo = tmp_path / "input.json"
    os.mkfifo(fifo)
    # Returns instead of hanging forever on the FIFO.
    assert cli_main(["--data", shelf] + command
                    + [str(fifo)]) == 1
    assert "not a regular file" in capsys.readouterr().err


def test_add_refuses_fifo_and_missing_file(tmp_path, capsys):
    shelf = str(tmp_path / "shelf")
    fifo = tmp_path / "book.txt"
    os.mkfifo(fifo)
    assert cli_main(["--data", shelf, "add", str(fifo),
                     "--title", "Doc"]) == 1
    assert cli_main(["--data", shelf, "add",
                     str(tmp_path / "missing.txt"),
                     "--title", "Doc"]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_add_refuses_device(tmp_path, capsys):
    if not os.path.exists("/dev/null"):
        pytest.skip("no /dev/null")
    shelf = str(tmp_path / "shelf")
    assert cli_main(["--data", shelf, "add", "/dev/null",
                     "--title", "Doc"]) == 1
    assert "not a regular file" in capsys.readouterr().err


def test_input_symlink_to_regular_file_still_reads(tmp_path, capsys):
    shelf, _ = _shelf_with_work(tmp_path, capsys)
    bundle = tmp_path / "bundle.json"
    assert cli_main(["--data", shelf, "export-catalog",
                     str(bundle)]) == 0
    link = tmp_path / "link.json"
    link.symlink_to(bundle)
    fresh = str(tmp_path / "fresh")
    assert cli_main(["--data", fresh, "import-catalog",
                     str(link)]) == 0
