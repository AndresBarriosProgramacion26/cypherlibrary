#!/usr/bin/env python3
"""Executable final-acceptance harness for CypherLibrary (LIV).

Runs the human-use acceptance flow the way a non-technical person
would, following only the project's own instructions, and prints a
PASS/FAIL line per step with evidence:

  1. install from zero into a temporary venv (``pip install .``)
     and check ``cypherlibrary --version``;
  2. open the reader on an empty shelf and check first-run guidance;
  3. check visible friction: reader startup line with its URL, and a
     port-already-in-use message without a traceback;
  4. create shelf A, add a short original work embedded below, find
     it by search, and read it in the browser reader (home, work
     page, reading page) over HTTP;
  5. start a separate node B, sync it from A, switch A off, and
     confirm B still serves the work byte-identical and
     hash-verifiable (the work ID is the SHA-256 of the bytes);
  6. check the served reader CSS carries the dark / old-gold /
     serif theme markers.

This harness only reports. It does not declare v1.0 done: the final
verdict belongs to a human/coordinator reviewing this report plus
the adversarial and hidden-client gates (see docs/ACCEPTANCE.md).

Usage:
    python3 scripts/final_acceptance.py              # full, installs
    python3 scripts/final_acceptance.py --skip-install
    python3 scripts/final_acceptance.py --keep       # keep temp dir

Exit code is 0 only when no step FAILs. ``--skip-install`` marks the
install step SKIP (using the current interpreter instead), so a
skip-install run is a rehearsal, never the final verdict.
Standard library only. Every subprocess and HTTP request has a
timeout, and every started process is stopped on the way out.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

WORK_TITLE = "The Shelf That Stayed"
WORK_AUTHOR = "Acceptance Fixture"
# Original short text written for this harness; no third-party rights.
WORK_TEXT = (
    "The Shelf That Stayed\n\n"
    "When the first shelf went dark, the little book did not mind. "
    "A second shelf, in another room, had already copied every page "
    "and checked every letter against the number written on its "
    "spine. So the story stayed readable, whole and unchanged, "
    "guarded by whoever chose to keep a copy.\n\n"
    "That is the whole promise: no single shelf is the library.\n"
)
WORK_BYTES = WORK_TEXT.encode("utf-8")
WORK_ID = "cl1-" + hashlib.sha256(WORK_BYTES).hexdigest()

CMD_TIMEOUT = 60
INSTALL_TIMEOUT = 600
HTTP_TIMEOUT = 5
WAIT_TIMEOUT = 30


@dataclass
class Check:
    name: str
    status: str  # "PASS", "FAIL", or "SKIP"
    evidence: str = ""


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    def add(self, name: str, ok: bool, evidence: str = "") -> bool:
        status = "PASS" if ok else "FAIL"
        self.checks.append(Check(name, status, _clip(evidence)))
        print(f"[{status}] {name}" + (f" -- {_clip(evidence)}" if evidence else ""))
        return ok

    def skip(self, name: str, evidence: str = "") -> None:
        self.checks.append(Check(name, "SKIP", _clip(evidence)))
        print(f"[SKIP] {name}" + (f" -- {_clip(evidence)}" if evidence else ""))


def _clip(text: str, limit: int = 220) -> str:
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."


def summarize(checks: list[Check]) -> tuple[int, int, int]:
    """Return (passed, failed, skipped) counts."""
    passed = sum(1 for c in checks if c.status == "PASS")
    failed = sum(1 for c in checks if c.status == "FAIL")
    skipped = sum(1 for c in checks if c.status == "SKIP")
    return passed, failed, skipped


def format_summary(checks: list[Check]) -> str:
    passed, failed, skipped = summarize(checks)
    lines = [
        "",
        f"FINAL ACCEPTANCE HARNESS: {passed} passed, {failed} failed, "
        f"{skipped} skipped, {len(checks)} total",
    ]
    if failed:
        lines.append("Failed steps:")
        lines += [f"  - {c.name}: {c.evidence}" for c in checks if c.status == "FAIL"]
    if skipped:
        lines.append(
            "Skipped steps mean this run is a rehearsal, not the final verdict."
        )
    lines.append(
        "This report is evidence for a human/coordinator verdict; "
        "it does not by itself declare v1.0 done."
    )
    return "\n".join(lines)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def run_cmd(argv: list[str], timeout: int = CMD_TIMEOUT,
            cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv, capture_output=True, text=True, timeout=timeout,
        cwd=str(cwd) if cwd else None,
    )


def http_get(url: str, timeout: int = HTTP_TIMEOUT) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": "acceptance"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return int(response.status), response.read()


def wait_http(url: str, timeout: int = WAIT_TIMEOUT) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            status, _ = http_get(url, timeout=2)
            if status == 200:
                return True
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(0.2)
    return False


class ManagedProcess:
    """A started shelf/reader process, always stopped on cleanup."""

    def __init__(self, argv: list[str], log_path: Path):
        self.log_path = log_path
        self._log = open(log_path, "w+", encoding="utf-8")
        # Unbuffered, as a person in a terminal would see the
        # startup line immediately instead of at process exit.
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        self.proc = subprocess.Popen(
            argv, stdout=self._log, stderr=subprocess.STDOUT, text=True,
            env=env,
        )

    def output(self) -> str:
        self._log.flush()
        self._log.seek(0)
        return self._log.read()

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self._log.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", action="store_true",
                        help="do not delete the temporary directory")
    parser.add_argument("--skip-install", action="store_true",
                        help="use the current interpreter instead of "
                             "installing into a fresh venv (rehearsal)")
    args = parser.parse_args(argv)

    report = Report()
    tmp = Path(tempfile.mkdtemp(prefix="liv-final-acceptance-"))
    processes: list[ManagedProcess] = []
    print(f"Acceptance workspace: {tmp}")
    try:
        # --- 1. Install from zero -----------------------------------
        if args.skip_install:
            cli = [sys.executable, "-m", "cypherlibrary"]
            report.skip("install from zero into a fresh venv",
                        "--skip-install: using the current interpreter")
        else:
            venv = tmp / "venv"
            made = run_cmd([sys.executable, "-m", "venv", str(venv)],
                           timeout=INSTALL_TIMEOUT)
            pip = venv / "bin" / "pip"
            installed = (
                run_cmd([str(pip), "install", "."], timeout=INSTALL_TIMEOUT,
                        cwd=REPO_ROOT)
                if made.returncode == 0 else made
            )
            cli = [str(venv / "bin" / "cypherlibrary")]
            report.add(
                "install from zero into a fresh venv (pip install .)",
                made.returncode == 0 and installed.returncode == 0,
                (installed.stdout + installed.stderr).strip().splitlines()[-1]
                if (installed.stdout + installed.stderr).strip() else "no output",
            )
        version = run_cmd(cli + ["--version"])
        report.add("cypherlibrary --version answers",
                   version.returncode == 0 and "cypherlibrary" in version.stdout,
                   version.stdout.strip() or version.stderr.strip())

        def shelf_cmd(data: Path, *rest: str) -> list[str]:
            return cli + ["--data", str(data), *rest]

        # --- 2. Empty shelf: guidance, startup line, port in use ----
        empty = tmp / "shelf-empty"
        empty_port = free_port()
        empty_reader = ManagedProcess(
            shelf_cmd(empty, "read", "--host", "127.0.0.1",
                      "--port", str(empty_port)),
            tmp / "empty-reader.log",
        )
        processes.append(empty_reader)
        empty_url = f"http://127.0.0.1:{empty_port}/"
        up = wait_http(empty_url)
        home = ""
        if up:
            _, body = http_get(empty_url)
            home = body.decode("utf-8", "replace")
        # The reader speaks Portuguese first; accept its guidance
        # in either language.
        guidance = (
            ("This shelf is empty" in home
             and "Getting your first works" in home)
            or ("Esta prateleira está vazia" in home
                and "Suas primeiras obras" in home))
        report.add("empty shelf reader opens with first-run guidance",
                   up and guidance,
                   "guidance heading present" if guidance
                   else _clip(home) or "reader did not answer")
        time.sleep(0.3)
        startup = empty_reader.output()
        report.add("reader startup line prints its URL",
                   empty_url.rstrip("/") in startup,
                   startup.strip().splitlines()[0] if startup.strip()
                   else "no startup output")
        # Visible aesthetics: dark background, old gold, serif type.
        markers = {
            "dark theme": "theme-dark" in home and "#14100b" in home,
            "old gold": "--gold:#c9a227" in home,
            "serif type": "Georgia" in home and "serif" in home,
        }
        report.add("reader CSS carries dark/gold/serif theme markers",
                   all(markers.values()),
                   ", ".join(f"{k}={'yes' if v else 'NO'}"
                             for k, v in markers.items()))
        # Port already in use: a human message, never a traceback.
        try:
            clash = run_cmd(
                shelf_cmd(empty, "read", "--host", "127.0.0.1",
                          "--port", str(empty_port)),
                timeout=15,
            )
            clash_out = clash.stdout + clash.stderr
            report.add(
                "port already in use gives a human message, no traceback",
                clash.returncode != 0 and "Traceback" not in clash_out
                and bool(re.search(r"in use|address|port", clash_out, re.I)),
                ("traceback shown to the user: " if "Traceback" in clash_out
                 else "")
                + (clash_out.strip().splitlines()[-1] if clash_out.strip()
                   else f"exit {clash.returncode}, no message"),
            )
        except subprocess.TimeoutExpired:
            report.add("port already in use gives a human message, no traceback",
                       False, "second reader hung instead of reporting the clash")
        empty_reader.stop()
        processes.remove(empty_reader)

        # --- 3. Shelf A: add, search, read --------------------------
        shelf_a = tmp / "shelf-a"
        work_file = tmp / "the-shelf-that-stayed.txt"
        work_file.write_bytes(WORK_BYTES)
        added = run_cmd(shelf_cmd(
            shelf_a, "add", str(work_file), "--title", WORK_TITLE,
            "--author", WORK_AUTHOR, "--language", "en",
            "--license", "Original text written for acceptance; free to copy",
            "--provenance", "embedded in scripts/final_acceptance.py",
        ))
        found_id = re.search(r"cl1-[0-9a-f]{64}", added.stdout + added.stderr)
        report.add("add a work to shelf A; ID is its SHA-256",
                   added.returncode == 0 and found_id is not None
                   and found_id.group(0) == WORK_ID,
                   f"expected {WORK_ID}, output: "
                   + _clip(added.stdout + added.stderr))
        searched = run_cmd(shelf_cmd(shelf_a, "search", "shelf that stayed"))
        report.add("search on shelf A finds the work",
                   searched.returncode == 0 and WORK_TITLE in searched.stdout,
                   _clip(searched.stdout) or _clip(searched.stderr))

        reader_port = free_port()
        reader_a = ManagedProcess(
            shelf_cmd(shelf_a, "read", "--host", "127.0.0.1",
                      "--port", str(reader_port)),
            tmp / "reader-a.log",
        )
        processes.append(reader_a)
        base_a = f"http://127.0.0.1:{reader_port}"
        up = wait_http(base_a + "/")
        pages: dict[str, str] = {}
        if up:
            for label, path in (("home", "/"), ("work", f"/work/{WORK_ID}"),
                                ("read", f"/read/{WORK_ID}")):
                try:
                    _, body = http_get(base_a + path)
                    pages[label] = body.decode("utf-8", "replace")
                except (OSError, urllib.error.URLError) as error:
                    pages[label] = f"<{error}>"
        report.add("reader home lists the work",
                   WORK_TITLE in pages.get("home", ""), base_a + "/")
        report.add("reader work page shows the work",
                   WORK_TITLE in pages.get("work", ""), f"/work/{WORK_ID}")
        report.add("reader reading page shows the text",
                   "no single shelf is the library" in pages.get("read", ""),
                   f"/read/{WORK_ID}")
        reader_a.stop()
        processes.remove(reader_a)

        # --- 4. Node B syncs from A, then A goes off ----------------
        serve_port = free_port()
        node_a = ManagedProcess(
            shelf_cmd(shelf_a, "serve", "--host", "127.0.0.1",
                      "--port", str(serve_port)),
            tmp / "node-a.log",
        )
        processes.append(node_a)
        origin = f"http://127.0.0.1:{serve_port}"
        up = wait_http(origin + "/info")
        report.add("shelf A serves for peers", up, origin + "/info")

        shelf_b = tmp / "shelf-b"
        synced = run_cmd(shelf_cmd(shelf_b, "sync", origin))
        report.add("separate node B syncs from A",
                   synced.returncode == 0,
                   _clip(synced.stdout) or _clip(synced.stderr))

        node_a.stop()
        processes.remove(node_a)
        try:
            http_get(origin + "/info", timeout=2)
            origin_gone = False
        except (OSError, urllib.error.URLError):
            origin_gone = True
        report.add("origin A switched off (no longer answers)",
                   origin_gone, origin)

        searched_b = run_cmd(shelf_cmd(shelf_b, "search", "shelf that stayed"))
        report.add("B still finds the work with A off",
                   searched_b.returncode == 0
                   and WORK_TITLE in searched_b.stdout,
                   _clip(searched_b.stdout) or _clip(searched_b.stderr))
        recovered = tmp / "recovered.txt"
        got = run_cmd(shelf_cmd(shelf_b, "get", WORK_ID,
                                "--out", str(recovered)))
        recovered_bytes = recovered.read_bytes() if recovered.exists() else b""
        report.add("B returns the work byte-identical and hash-verifiable",
                   got.returncode == 0 and recovered_bytes == WORK_BYTES
                   and "cl1-" + hashlib.sha256(recovered_bytes).hexdigest()
                   == WORK_ID,
                   f"{len(recovered_bytes)} bytes, sha256 "
                   f"{hashlib.sha256(recovered_bytes).hexdigest()[:16]}...")

        reader_b_port = free_port()
        reader_b = ManagedProcess(
            shelf_cmd(shelf_b, "read", "--host", "127.0.0.1",
                      "--port", str(reader_b_port)),
            tmp / "reader-b.log",
        )
        processes.append(reader_b)
        base_b = f"http://127.0.0.1:{reader_b_port}"
        up = wait_http(base_b + "/")
        download = b""
        read_b = ""
        if up:
            try:
                _, download = http_get(base_b + f"/download/{WORK_ID}")
                _, body = http_get(base_b + f"/read/{WORK_ID}")
                read_b = body.decode("utf-8", "replace")
            except (OSError, urllib.error.URLError):
                pass
        report.add("B reader downloads the verified copy with A off",
                   download == WORK_BYTES,
                   f"{len(download)} bytes from /download/{WORK_ID}")
        report.add("B reader reading page shows the text with A off",
                   "no single shelf is the library" in read_b,
                   f"/read/{WORK_ID}")
        reader_b.stop()
        processes.remove(reader_b)
    except Exception as error:  # harness itself must report, not crash mute
        report.add("harness completed without internal error", False,
                   f"{type(error).__name__}: {error}")
    finally:
        for process in processes:
            try:
                process.stop()
            except Exception:
                pass
        if args.keep:
            print(f"Kept acceptance workspace: {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    print(format_summary(report.checks))
    _, failed, _ = summarize(report.checks)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
