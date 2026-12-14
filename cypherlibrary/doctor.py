"""Read-only integrity audit of a volunteer's shelf (``doctor``).

The bad days are the point of this project, and the quietest bad day
is bit rot: a chunk flips a byte on disk, ``stats`` and ``list`` keep
looking fine, and the loss is discovered only when a reader asks for
the work — possibly after every other shelf that held it is gone.
``doctor`` is the check an operator can run on a schedule (or after a
crash, a disk scare, or restoring a backup) to learn whether the
shelf on disk is actually the shelf they think it is.

The audit is strictly read-only and works directly on the data
directory rather than constructing a :class:`~cypherlibrary.node.Node`:
loading a node creates the directory if missing, prunes and rewrites
the full-text index, silently drops chunks that no longer hash to
their name, and refuses to start at all on some corrupt state files.
An audit must do none of that — it reports what is there, including
the files a node would refuse or silently skip, and changes nothing.
It never deletes, repairs, pins, dials a peer, or rewrites state;
each finding carries a plain-language suggested next step and the
operator decides.

Checks: every state file present parses and its entries verify
(catalog records and collections by signature, manifests
structurally, fail-closed files such as the trust list, policy,
pledges, and key statements by their own parsers); every work with a
manifest assembles from its chunks and hashes to its work ID
(missing, corrupt, and wrong-size chunks distinguished from a
manifest that does not assemble into the work it names); pending
partials counted with their missing chunks; orphan chunks no
manifest references counted with their bytes; storage used against
the disk budget when one is given; expired peer announcements and
holder statements counted. Corrupt or hostile local state degrades
to a reported finding, never a traceback.

The audit hashes every held byte, streaming chunk files one at a
time, so memory stays bounded but a large shelf takes a while —
that is the price of actually checking, and the help text says so.
"""

from __future__ import annotations

import hashlib
import os
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

from .catalog import CatalogRecord, Collection
from .holders import HolderStatement
from .identity import load_identity_file
from .keystatements import KeyStatement
from .peers import PeerAnnouncement
from .pledges import MAX_PLEDGE_FUTURE_SKEW, Pledge
from .policy import PinPolicy
from .statefile import MAX_STATE_FILE_BYTES, read_state_json
from .trust import TrustList
from .work import IntegrityError, Manifest, is_hex, is_valid_work_id

PROBLEM = "problem"
WARNING = "warning"

# MAX_STATE_FILE_BYTES comes from statefile.py: doctor, repair, and
# the node itself apply the same cap, so an audit never blesses a
# file the shelf would refuse (or the reverse).
# Individual findings are listed up to a cap per check, then counted:
# a shelf with ten thousand broken works needs the count and a few
# examples, not ten thousand lines.
MAX_EXAMPLES = 20
_HASH_BLOCK = 1024 * 1024

# Files whose corruption stops a node from starting (fail closed, so
# operator choices are never silently dropped) vs files a node loads
# best-effort. Either way doctor reports; the suggestion differs.
_FAIL_CLOSED = {
    "trust.json": "deleting it means nobody is blocked",
    "policy.json": "deleting it means pin everything offered",
    "declined.json": "deleting it means sync may re-pin works you unpinned",
    "pledges.json": "deleting it means no pledge binds this shelf",
    "key_statements.json": (
        "deleting it means no curator is treated as revoked or "
        "rotated until statements gossip back"
    ),
}
# Derived or personal state: losing it loses speed, bookmarks, or
# display settings,
# never books, so corruption is a warning rather than a problem.
_DERIVED = {"holdings.json", "fulltext_index.json", "reading.json",
            "display.json", "reputation.json"}


def _printable(text: object, limit: int = 120) -> str:
    """Untrusted strings (titles, names) reach the terminal: strip
    control characters so a hostile record cannot repaint the
    operator's screen, and bound the length."""
    cleaned = "".join(
        char if char.isprintable() else "?" for char in str(text)
    ).strip()
    return cleaned[:limit]


@dataclass
class Finding:
    severity: str  # PROBLEM or WARNING
    check: str
    message: str
    suggestion: str

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "check": self.check,
            "message": self.message,
            "suggestion": self.suggestion,
        }


@dataclass
class DoctorReport:
    data_dir: str
    findings: list[Finding] = field(default_factory=list)
    summary: dict = field(default_factory=dict)

    @property
    def problems(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == PROBLEM]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == WARNING]

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def exit_code(self) -> int:
        """1 when problems were found, 0 otherwise. Warnings alone
        exit 0: they describe waste or staleness (orphan chunks,
        expired announcements), not a shelf that is broken, and a
        scheduled check should not alarm on them. Scripts that care
        can read the counts from ``--json``."""
        return 1 if self.problems else 0

    def to_dict(self) -> dict:
        return {
            "data_dir": self.data_dir,
            "ok": self.ok,
            "problems": len(self.problems),
            "warnings": len(self.warnings),
            "summary": self.summary,
            "findings": [finding.to_dict() for finding in self.findings],
        }


class _Audit:
    def __init__(self, path: Path, max_storage_bytes: int | None,
                 now: int) -> None:
        self.path = path
        self.max_storage_bytes = max_storage_bytes
        self.now = now
        self.report = DoctorReport(data_dir=str(path))
        self._example_counts: dict[str, int] = {}
        self._suppressed: dict[str, int] = {}
        # Parsed state, filled in as checks run.
        self.records: list[CatalogRecord] = []
        self.collections: list[Collection] = []
        self.manifests: dict[str, Manifest] = {}
        self.pending: dict[str, Manifest] = {}
        self.pinned: set[str] = set()
        self.trust_list: TrustList | None = None
        self.key_statements: dict[str, KeyStatement] = {}
        # Chunk inventory: chunk ID -> file size on disk.
        self.chunk_files: dict[str, int] = {}
        # Chunk ID -> True when its bytes hash to its name.
        self.chunk_valid: dict[str, bool] = {}

    # -- findings ---------------------------------------------------
    def add(self, severity: str, check: str, message: str,
            suggestion: str, *, example: bool = False) -> None:
        if example:
            shown = self._example_counts.get(check, 0)
            if shown >= MAX_EXAMPLES:
                self._suppressed[check] = self._suppressed.get(check, 0) + 1
                return
            self._example_counts[check] = shown + 1
        self.report.findings.append(
            Finding(severity, check, message, suggestion))

    def flush_suppressed(self) -> None:
        for check, count in sorted(self._suppressed.items()):
            self.report.findings.append(Finding(
                PROBLEM, check,
                f"and {count} more finding(s) of the same kind "
                f"(only the first {MAX_EXAMPLES} are listed)",
                "fix the listed ones first, then run doctor again "
                "to see the rest",
            ))

    # -- state files --------------------------------------------------
    def read_state(self, filename: str):
        """Parsed JSON for a state file, or None when absent or
        unusable (a finding is recorded for the unusable case)."""
        file = self.path / filename
        # lexists: a dangling symlink is present-but-unreadable
        # state (for trust.json, the difference between "nobody is
        # blocked" and a shelf that refuses to start), not absence.
        if not os.path.lexists(file):
            return None
        severity = WARNING if filename in _DERIVED else PROBLEM
        try:
            size = file.lstat().st_size
        except OSError as error:
            self.add(severity, "state-file",
                     f"{filename} cannot be examined: {error}",
                     "check the file's permissions and the disk's health")
            return None
        if size > MAX_STATE_FILE_BYTES:
            self.add(severity, "state-file",
                     f"{filename} is {size} bytes, larger than any "
                     f"state file this shelf writes",
                     "restore it from a backup, or move it aside and "
                     "let the shelf rebuild it by syncing")
            return None
        try:
            return read_state_json(file)
        except (OSError, ValueError) as error:
            if filename in _FAIL_CLOSED:
                suggestion = (
                    f"the shelf refuses to start while this file is "
                    f"unreadable; fix it, restore a backup, or delete "
                    f"it ({_FAIL_CLOSED[filename]})"
                )
            elif filename in _DERIVED:
                suggestion = (
                    "this file is derived/personal state, so no book "
                    "is lost; deleting it is safe and it will be "
                    "rebuilt or restarted empty"
                )
            else:
                suggestion = (
                    "restore it from a backup, or move it aside and "
                    "sync from a peer to rebuild it; works whose "
                    "chunks are still on disk are not lost"
                )
            self.add(severity, "state-file",
                     f"{filename} is not readable JSON ({error}); "
                     f"whatever it held is not being loaded",
                     suggestion)
            return None

    def read_list(self, filename: str) -> list:
        data = self.read_state(filename)
        if data is None:
            return []
        if not isinstance(data, list):
            severity = WARNING if filename in _DERIVED else PROBLEM
            self.add(severity, "state-file",
                     f"{filename} should hold a JSON list but does not",
                     "restore it from a backup, or move it aside and "
                     "let the shelf rebuild it by syncing")
            return []
        return data

    def check_fail_closed_files(self) -> None:
        trust = self.read_state("trust.json")
        if trust is not None:
            try:
                self.trust_list = TrustList.from_dict(trust)
            except (ValueError, TypeError) as error:
                self.add(PROBLEM, "state-file",
                         f"trust.json is not a valid blocklist ({error}); "
                         f"the shelf refuses to start",
                         "fix it, restore a backup, or delete it "
                         "(deleting it means nobody is blocked)")
        policy = self.read_state("policy.json")
        if policy is not None:
            try:
                PinPolicy.from_dict(policy)
            except (ValueError, TypeError) as error:
                self.add(PROBLEM, "state-file",
                         f"policy.json is not a valid pinning policy "
                         f"({error}); the shelf refuses to start",
                         "fix it, restore a backup, or delete it "
                         "(deleting it means pin everything offered)")
        declined = self.read_state("declined.json")
        if declined is not None:
            if not isinstance(declined, list):
                self.add(PROBLEM, "state-file",
                         "declined.json should hold a JSON list but "
                         "does not; the shelf refuses to start",
                         "fix it, restore a backup, or delete it "
                         "(deleting it means sync may re-pin works "
                         "you unpinned)")
            else:
                bad = sum(1 for item in declined
                          if not is_valid_work_id(item))
                if bad:
                    self.add(PROBLEM, "state-file",
                             f"declined.json holds {bad} entr"
                             f"{'y' if bad == 1 else 'ies'} that are "
                             f"not work IDs; the shelf refuses to "
                             f"start rather than silently drop an "
                             f"unpin decision",
                             "fix it, restore a backup, or delete it "
                             "(deleting it means sync may re-pin works "
                             "you unpinned)")
        pledges = self.read_list("pledges.json")
        expired_pledges = 0
        bad_pledges = 0
        for item in pledges:
            try:
                pledge = Pledge.from_dict(item)
                if pledge.pledged_at > self.now + MAX_PLEDGE_FUTURE_SKEW:
                    raise ValueError("pledge is dated in the future")
            except (ValueError, TypeError):
                bad_pledges += 1
                continue
            if not pledge.is_active(self.now):
                expired_pledges += 1
        if bad_pledges:
            self.add(PROBLEM, "state-file",
                     f"pledges.json holds {bad_pledges} malformed "
                     f"pledge(s); the shelf refuses to start",
                     "fix the file or restore a backup; deleting it "
                     "means no pledge binds this shelf")
        self.report.summary["pledges"] = len(pledges) - bad_pledges
        self.report.summary["pledges_expired"] = expired_pledges

        statements = self.read_list("key_statements.json")
        bad_statements = 0
        for item in statements:
            try:
                statement = KeyStatement.from_dict(item)
                if not statement.verify():
                    raise ValueError("signature does not verify")
                if not statement.is_timely(self.now):
                    raise ValueError("statement is future-dated")
            except (ValueError, TypeError, AttributeError):
                bad_statements += 1
                continue
            self.key_statements[statement.curator] = statement
        if bad_statements:
            self.add(PROBLEM, "state-file",
                     f"key_statements.json holds {bad_statements} "
                     f"statement(s) that do not verify or are future-dated; the shelf "
                     f"refuses to start",
                     "restore a backup; deleting the file means no "
                     "curator is treated as revoked or rotated until "
                     "statements gossip back from peers")
        self.report.summary["key_statements"] = len(self.key_statements)

    def check_derived_files(self) -> None:
        for filename in sorted(_DERIVED):
            self.read_state(filename)
        # The full-text index key is derived too, but it is not JSON:
        # an unusable one only means cached entries stop verifying
        # and are re-extracted, never that a book is lost.
        key_file = self.path / "fulltext_index.key"
        if key_file.is_symlink() or (key_file.exists()
                                     and not key_file.is_file()):
            self.add(WARNING, "state-file",
                     "fulltext_index.key is not a regular file; cached "
                     "full-text entries will not verify and will be "
                     "re-extracted",
                     "deleting it is safe; a fresh key is minted on "
                     "the next search that caches text")

    def check_keys(self) -> None:
        for filename, label in (("curator.key", "curator"),
                                ("node.key", "node")):
            file = self.path / filename
            try:
                # tighten_permissions=False: diagnosing must not
                # quietly fix the mode before reporting it below.
                # A dangling symlink counts as present and unusable,
                # not as no key at all.
                if load_identity_file(
                        file, tighten_permissions=False) is None:
                    continue
            except (OSError, ValueError):
                self.add(PROBLEM, "key-file",
                         f"{filename} is present but is not a usable "
                         f"{label} key",
                         f"restore it from your backup; without it "
                         f"this shelf cannot publish as the same "
                         f"{label} identity, and a new key is a new "
                         f"pseudonym")
                continue
            try:
                mode = file.lstat().st_mode
            except OSError:
                continue
            if os.name == "posix" and mode & 0o077:
                self.add(WARNING, "key-file",
                         f"{filename} is readable by other users on "
                         f"this machine (mode {mode & 0o777:03o})",
                         f"restrict it, e.g. chmod 600 {filename}; "
                         f"anyone holding it can publish as you")

    # -- catalog ------------------------------------------------------
    def check_catalog(self) -> None:
        malformed = invalid = 0
        examples: list[str] = []
        for item in self.read_list("records.json"):
            if not isinstance(item, dict):
                malformed += 1
                continue
            try:
                record = CatalogRecord.from_dict(item)
            except (TypeError, ValueError):
                malformed += 1
                continue
            try:
                verified = record.verify()
            except Exception:
                verified = False
            if not verified:
                invalid += 1
                title = _printable(item.get("title", ""))
                if title and len(examples) < 5:
                    examples.append(repr(title))
                continue
            self.records.append(record)
        if malformed:
            self.add(PROBLEM, "catalog",
                     f"records.json holds {malformed} malformed "
                     f"record(s) that cannot be read at all",
                     "sync from a peer to rebuild the catalog; the "
                     "next save drops the malformed entries")
        if invalid:
            shown = f" (e.g. {', '.join(examples)})" if examples else ""
            self.add(PROBLEM, "catalog",
                     f"{invalid} catalog record(s) no longer verify "
                     f"against their curator's signature{shown}; "
                     f"they are not loaded or served",
                     "this means the file was edited or corrupted "
                     "after signing; sync from a peer to fetch clean "
                     "copies, and check the disk if it recurs")
        self.report.summary["records"] = len(self.records)
        self.report.summary["records_invalid"] = malformed + invalid

        malformed = invalid = 0
        for item in self.read_list("collections.json"):
            if not isinstance(item, dict):
                malformed += 1
                continue
            try:
                collection = Collection.from_dict(item)
            except (TypeError, ValueError):
                malformed += 1
                continue
            try:
                verified = collection.verify()
            except Exception:
                verified = False
            if not verified:
                invalid += 1
                continue
            self.collections.append(collection)
        if malformed:
            self.add(PROBLEM, "catalog",
                     f"collections.json holds {malformed} malformed "
                     f"collection(s) that cannot be read at all",
                     "sync from a peer to rebuild them; the next "
                     "save drops the malformed entries")
        if invalid:
            self.add(PROBLEM, "catalog",
                     f"{invalid} collection(s) no longer verify "
                     f"against their curator's signature; they are "
                     f"not loaded or served",
                     "sync from a peer to fetch clean copies, and "
                     "check the disk if it recurs")
        self.report.summary["collections"] = len(self.collections)
        self.report.summary["collections_invalid"] = malformed + invalid

        # Material the shelf would refuse today (blocked or revoked
        # curator) still sitting in the files: harmless, dropped on
        # the next save, but worth saying out loud.
        refused = 0
        for record in self.records:
            if self.trust_list is not None and \
                    self.trust_list.is_blocked(record.curator):
                refused += 1
                continue
            statement = self.key_statements.get(record.curator)
            if statement is not None and \
                    not statement.accepts_material(record.created_at):
                refused += 1
        if refused:
            self.add(WARNING, "catalog",
                     f"{refused} record(s) on disk are from blocked "
                     f"or revoked/rotated curators and are not loaded",
                     "no action needed; the next save drops them")
        self.report.summary["records_refused"] = refused

    def check_manifests(self) -> None:
        for filename, target in (("manifests.json", self.manifests),
                                 ("pending.json", self.pending)):
            malformed = duplicates = 0
            for item in self.read_list(filename):
                try:
                    manifest = Manifest.from_dict(item)
                except (IntegrityError, TypeError, ValueError,
                        AttributeError):
                    malformed += 1
                    continue
                if manifest.work_id in target:
                    duplicates += 1
                target[manifest.work_id] = manifest
            if malformed:
                self.add(PROBLEM, "manifests",
                         f"{filename} holds {malformed} malformed "
                         f"manifest(s); those works cannot be "
                         f"assembled or fetched by chunk",
                         "sync from a peer that holds the works to "
                         "fetch clean manifests")
            if duplicates:
                self.add(WARNING, "manifests",
                         f"{filename} lists {duplicates} work(s) more "
                         f"than once; only the last entry is used",
                         "no action needed; the next save rewrites "
                         "the file without duplicates")
        both = set(self.manifests) & set(self.pending)
        if both:
            self.add(WARNING, "manifests",
                     f"{len(both)} work(s) are listed as both held "
                     f"and pending; the held manifest wins",
                     "no action needed; the next save drops the "
                     "pending copies")
            for work_id in both:
                del self.pending[work_id]

        pinned = self.read_state("pinned.json")
        if pinned is not None:
            if not isinstance(pinned, list):
                self.add(PROBLEM, "state-file",
                         "pinned.json should hold a JSON list but "
                         "does not; no work counts as pinned",
                         "restore it from a backup; until then sync "
                         "may treat works you meant to keep as "
                         "unpinned")
            else:
                bad = 0
                for item in pinned:
                    if is_valid_work_id(item):
                        self.pinned.add(item)
                    else:
                        bad += 1
                if bad:
                    self.add(WARNING, "state-file",
                             f"pinned.json holds {bad} entr"
                             f"{'y' if bad == 1 else 'ies'} that are "
                             f"not work IDs; they are ignored",
                             "no action needed; the next save "
                             "rewrites the file without them")
        self.report.summary["works_pinned"] = len(self.pinned)

    def check_announcements(self) -> None:
        expired = invalid = fresh = 0
        for item in self.read_list("peers.json"):
            try:
                announcement = PeerAnnouncement.from_dict(item)
                if not announcement.verify():
                    raise ValueError("signature does not verify")
            except (TypeError, ValueError, AttributeError):
                invalid += 1
                continue
            if announcement.is_fresh(self.now):
                fresh += 1
            else:
                expired += 1
        if invalid:
            self.add(WARNING, "peers",
                     f"peers.json holds {invalid} announcement(s) "
                     f"that do not verify; they are ignored",
                     "no action needed; announcements re-gossip on "
                     "sync and the next save drops these")
        self.report.summary["peers_fresh"] = fresh
        self.report.summary["peers_expired"] = expired

        expired = invalid = fresh = 0
        for item in self.read_list("holder_statements.json"):
            try:
                statement = HolderStatement.from_dict(item)
                if not statement.verify():
                    raise ValueError("signature does not verify")
            except (TypeError, ValueError, AttributeError):
                invalid += 1
                continue
            if statement.is_fresh(self.now):
                fresh += 1
            else:
                expired += 1
        if invalid:
            self.add(WARNING, "holders",
                     f"holder_statements.json holds {invalid} "
                     f"statement(s) that do not verify; they are "
                     f"ignored",
                     "no action needed; statements re-gossip on "
                     "sync and the next save drops these")
        self.report.summary["holder_statements_fresh"] = fresh
        self.report.summary["holder_statements_expired"] = expired

    # -- chunks and works ---------------------------------------------
    def inventory_chunks(self) -> None:
        chunk_dir = self.path / "chunks"
        stray = stray_bytes = 0
        if chunk_dir.is_symlink() or (os.path.lexists(chunk_dir)
                                      and not chunk_dir.is_dir()):
            # Never inventory through a link: the outside files
            # are not this shelf's chunks, and the node refuses to
            # start (and to save) while chunks/ is not a plain
            # directory, because its save-time prune would delete
            # 64-hex files in the target directory.
            self.add(PROBLEM, "chunks",
                     "the chunks path is "
                     + ("a symbolic link" if chunk_dir.is_symlink()
                        else "not a directory")
                     + ", not a plain chunks directory inside the "
                     "shelf; its contents were not counted as this "
                     "shelf's chunks",
                     "move it aside and restore the chunks "
                     "directory from a backup, or let the shelf "
                     "rebuild it by syncing; the shelf refuses to "
                     "start until then")
        elif chunk_dir.is_dir():
            try:
                entries = list(chunk_dir.iterdir())
            except OSError as error:
                self.add(PROBLEM, "chunks",
                         f"the chunks directory cannot be listed: "
                         f"{error}",
                         "check permissions and the disk's health; "
                         "without it no held work can be served")
                entries = []
            for entry in entries:
                try:
                    # lstat: a chunk symlink to an outside file is
                    # stray, not a chunk this shelf holds.
                    info = entry.lstat()
                    if not stat.S_ISREG(info.st_mode):
                        stray += 1
                        continue
                    size = info.st_size
                except OSError:
                    stray += 1
                    continue
                if is_hex(entry.name, 64):
                    self.chunk_files[entry.name] = size
                else:
                    stray += 1
                    stray_bytes += size
        elif self.manifests or self.pending:
            self.add(PROBLEM, "chunks",
                     "the chunks directory is missing, but manifests "
                     "say this shelf holds works",
                     "restore the chunks directory from a backup, or "
                     "sync from a peer to fetch the works again")
        if stray:
            self.add(WARNING, "chunks",
                     f"{stray} file(s) in the chunks directory are "
                     f"not chunks ({stray_bytes} bytes) and are "
                     f"ignored by the shelf",
                     "move them elsewhere if they are yours; "
                     "doctor never deletes anything")
        self.report.summary["chunk_files"] = len(self.chunk_files)
        self.report.summary["chunk_bytes_on_disk"] = sum(
            self.chunk_files.values())

    def _hash_chunk(self, chunk_id: str, work_hasher=None) -> bool:
        """Stream one chunk file, checking it hashes to its name and
        optionally feeding its bytes to a work hasher. The verdict
        is cached; the bytes still stream for each work that needs
        them, so memory stays at one block."""
        chunk_hasher = hashlib.sha256()
        try:
            with open(self.path / "chunks" / chunk_id, "rb") as handle:
                while True:
                    block = handle.read(_HASH_BLOCK)
                    if not block:
                        break
                    chunk_hasher.update(block)
                    if work_hasher is not None:
                        work_hasher.update(block)
        except OSError:
            self.chunk_valid[chunk_id] = False
            return False
        valid = chunk_hasher.hexdigest() == chunk_id
        self.chunk_valid[chunk_id] = valid
        return valid

    def _title_for(self, work_id: str) -> str:
        for record in self.records:
            if record.work_id == work_id:
                title = _printable(record.title)
                if title:
                    return f"{title!r} ({work_id})"
        return work_id

    def check_works(self) -> None:
        held_complete = 0
        referenced: set[str] = set()
        for manifest in self.manifests.values():
            referenced.update(manifest.chunk_ids)
        for manifest in self.pending.values():
            referenced.update(manifest.chunk_ids)

        for work_id in sorted(self.manifests):
            manifest = self.manifests[work_id]
            missing = corrupt = wrong_size = 0
            work_hasher = hashlib.sha256()
            for index, chunk_id in enumerate(manifest.chunk_ids):
                if chunk_id not in self.chunk_files:
                    missing += 1
                    continue
                if self.chunk_files[chunk_id] != \
                        manifest.expected_chunk_length(index):
                    wrong_size += 1
                if not self._hash_chunk(chunk_id, work_hasher):
                    corrupt += 1
            pinned_note = " This work is pinned here." \
                if work_id in self.pinned else ""
            if missing or corrupt or wrong_size:
                parts = []
                if missing:
                    parts.append(f"{missing} chunk(s) missing")
                if corrupt:
                    parts.append(f"{corrupt} chunk(s) corrupt "
                                 f"(bytes no longer hash to their name)")
                if wrong_size:
                    parts.append(f"{wrong_size} chunk(s) the wrong size")
                self.add(
                    PROBLEM, "works",
                    f"{self._title_for(work_id)} cannot be assembled: "
                    f"{', '.join(parts)} of {manifest.chunk_count}."
                    f"{pinned_note}",
                    "sync from a peer that holds the work to fetch "
                    "the missing or damaged chunks again; if no peer "
                    "has it, this copy is lost — check 'health' for "
                    "other known copies",
                    example=True,
                )
                continue
            if f"cl1-{work_hasher.hexdigest()}" != work_id:
                self.add(
                    PROBLEM, "works",
                    f"{self._title_for(work_id)}: every chunk is "
                    f"present and intact, but together they do not "
                    f"hash to the work ID — the manifest does not "
                    f"describe this work.{pinned_note}",
                    "sync from a peer that holds the work; a clean "
                    "manifest and chunks replace the mismatched ones",
                    example=True,
                )
                continue
            held_complete += 1

        # Pinned works with no manifest at all: the shelf promised
        # to keep something it cannot even describe.
        for work_id in sorted(self.pinned - set(self.manifests)
                              - set(self.pending)):
            self.add(
                PROBLEM, "works",
                f"{self._title_for(work_id)} is pinned here but has "
                f"no manifest on this shelf, so nothing of it is held",
                "sync from a peer that holds the work, or unpin it "
                "if you no longer mean to keep it",
                example=True,
            )

        # Records whose signed size/Merkle claims disagree with the
        # manifest on disk: one of the two is not about this copy.
        mismatched = 0
        for record in self.records:
            manifest = self.manifests.get(record.work_id)
            if manifest is None:
                continue
            if record.size != manifest.size or \
                    record.chunk_count != manifest.chunk_count or \
                    (record.merkle_root and
                     record.merkle_root != manifest.merkle_root):
                mismatched += 1
        if mismatched:
            self.add(WARNING, "works",
                     f"{mismatched} catalog record(s) describe a "
                     f"different size or chunk layout than the "
                     f"manifest held here for the same work ID",
                     "sync from a peer to reconcile; the work bytes "
                     "themselves are verified against the work ID "
                     "either way")

        known = {record.work_id for record in self.records}
        manifest_only = [work_id for work_id in self.manifests
                         if work_id not in known]
        if manifest_only:
            self.add(WARNING, "works",
                     f"{len(manifest_only)} held work(s) have a "
                     f"manifest but no catalog record, so readers "
                     f"cannot find them by search",
                     "sync from a peer to fetch the catalog records")
        catalog_only = [work_id for work_id in known
                        if work_id not in self.manifests
                        and work_id not in self.pending]
        self.report.summary["works_held_complete"] = held_complete
        self.report.summary["works_with_manifest"] = len(self.manifests)
        self.report.summary["works_catalog_only"] = len(catalog_only)

        # Pending partials: normal resumable state, reported with
        # what is still missing; corrupt pending chunks are the
        # only surprise worth a warning.
        pending_rows = []
        corrupt_pending = 0
        for work_id in sorted(self.pending):
            manifest = self.pending[work_id]
            have = missing = 0
            for chunk_id in set(manifest.chunk_ids):
                if chunk_id not in self.chunk_files:
                    missing += 1
                elif self._hash_chunk(chunk_id):
                    have += 1
                else:
                    corrupt_pending += 1
                    missing += 1
            pending_rows.append({
                "work_id": work_id,
                "chunks_have": have,
                "chunks_missing": missing,
                "chunks_total": len(set(manifest.chunk_ids)),
            })
        if corrupt_pending:
            self.add(WARNING, "pending",
                     f"{corrupt_pending} chunk(s) kept for pending "
                     f"works are corrupt and will be fetched again",
                     "no action needed beyond syncing from a peer "
                     "that holds those works")
        self.report.summary["works_pending"] = len(pending_rows)
        self.report.summary["pending"] = pending_rows

        # Orphans: intact chunks nothing references. They cost disk
        # and prove nothing; a corrupt unreferenced chunk is just
        # waste too, counted with them.
        orphan_count = orphan_bytes = corrupt_orphans = 0
        for chunk_id, size in self.chunk_files.items():
            if chunk_id in referenced:
                continue
            orphan_count += 1
            orphan_bytes += size
            if not self._hash_chunk(chunk_id):
                corrupt_orphans += 1
        if orphan_count:
            corrupt_note = f", {corrupt_orphans} of them corrupt" \
                if corrupt_orphans else ""
            self.add(WARNING, "chunks",
                     f"{orphan_count} chunk(s) on disk "
                     f"({orphan_bytes} bytes{corrupt_note}) are not "
                     f"referenced by any held or pending work",
                     "they are leftovers (an unpin, a replaced "
                     "manifest, a restored backup); the shelf "
                     "ignores them, and doctor never deletes — "
                     "remove them by hand only if you are sure no "
                     "backup manifest needs them")
        self.report.summary["orphan_chunks"] = orphan_count
        self.report.summary["orphan_bytes"] = orphan_bytes
        self.report.summary["corrupt_chunks"] = sum(
            1 for valid in self.chunk_valid.values() if not valid)

        if self.max_storage_bytes is not None:
            used = sum(self.chunk_files.values())
            self.report.summary["storage_budget_bytes"] = \
                self.max_storage_bytes
            if used > self.max_storage_bytes:
                self.add(WARNING, "storage",
                         f"chunks on disk use {used} bytes, over the "
                         f"{self.max_storage_bytes}-byte budget; "
                         f"sync will skip new works until space frees",
                         "unpin works you no longer mean to keep, or "
                         "raise the budget (--max-storage-mb)")

    def run(self) -> DoctorReport:
        if not self.path.is_dir():
            self.add(PROBLEM, "shelf",
                     f"no shelf directory at {self.path}",
                     "check --data; doctor audits an existing shelf "
                     "and never creates one")
            return self.report
        try:
            self.check_fail_closed_files()
            self.check_derived_files()
            self.check_keys()
            self.check_catalog()
            self.check_manifests()
            self.check_announcements()
            self.inventory_chunks()
            self.check_works()
        except Exception as error:  # audit must report, not crash
            self.add(PROBLEM, "doctor",
                     f"the audit itself hit an unexpected error "
                     f"({type(error).__name__}: "
                     f"{_printable(error)}); findings above may be "
                     f"incomplete",
                     "keep a copy of this shelf as it is and report "
                     "the error; do not delete state to make it go "
                     "away")
        self.flush_suppressed()
        return self.report


def audit_shelf(path: str | Path,
                max_storage_bytes: int | None = None,
                now: int | None = None) -> DoctorReport:
    """Audit the shelf at ``path`` read-only and return the report.

    ``max_storage_bytes`` is the operator's disk budget when one is
    in force (the CLI passes ``--max-storage-mb``); without it the
    storage check reports usage only. ``now`` overrides the clock
    for expiry counts (tests).
    """
    return _Audit(Path(path), max_storage_bytes,
                  int(time.time()) if now is None else now).run()


def format_report(report: DoctorReport) -> str:
    """Plain-language rendering for the terminal. All untrusted
    strings were sanitized when findings were built."""
    summary = report.summary
    lines = [f"Doctor audit of {report.data_dir} (read-only; "
             f"nothing was changed)"]
    if summary:
        lines.append(
            f"  records: {summary.get('records', 0)}"
            f"  collections: {summary.get('collections', 0)}"
            f"  works held complete: "
            f"{summary.get('works_held_complete', 0)}"
            f"/{summary.get('works_with_manifest', 0)}"
            f"  pinned: {summary.get('works_pinned', 0)}"
            f"  pending: {summary.get('works_pending', 0)}"
            f"  catalog-only: {summary.get('works_catalog_only', 0)}"
        )
        lines.append(
            f"  chunks on disk: {summary.get('chunk_files', 0)}"
            f" ({summary.get('chunk_bytes_on_disk', 0)} bytes)"
            f"  orphan chunks: {summary.get('orphan_chunks', 0)}"
            f" ({summary.get('orphan_bytes', 0)} bytes)"
            f"  peers fresh/expired: {summary.get('peers_fresh', 0)}"
            f"/{summary.get('peers_expired', 0)}"
            f"  holder statements fresh/expired: "
            f"{summary.get('holder_statements_fresh', 0)}"
            f"/{summary.get('holder_statements_expired', 0)}"
        )
        for row in summary.get("pending", []):
            lines.append(
                f"  pending {row['work_id']}: "
                f"{row['chunks_have']}/{row['chunks_total']} chunks "
                f"here, {row['chunks_missing']} still missing"
            )
    if not report.findings:
        lines.append("OK: no problems or warnings. Every held work "
                     "assembles and verifies, and the catalog "
                     "signatures check out.")
        return "\n".join(lines)
    for finding in report.findings:
        label = "PROBLEM" if finding.severity == PROBLEM else "warning"
        lines.append(f"{label} [{finding.check}] {finding.message}")
        lines.append(f"  next step: {finding.suggestion}")
    lines.append(
        f"Result: {len(report.problems)} problem(s), "
        f"{len(report.warnings)} warning(s)."
        + ("" if report.problems else
           " Warnings alone do not mean the shelf is broken.")
    )
    return "\n".join(lines)
