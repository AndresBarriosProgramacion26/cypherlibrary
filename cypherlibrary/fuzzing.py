"""Deterministic mutation fuzzing of selected hostile-input parsers.

The parsers named in ``_BYTE_TARGETS``/``_OBJECT_CLASSES`` below,
plus bundle import and blocklist parsing — a catalog bundle,
a starter-commons package, a peer directory, a fetch list, an EPUB or
PDF a curator was handed — must end in one of
two ways: accepted after verification, or refused with the parser's
documented error (a ``ValueError`` subclass) or a counted rejection.
Any other exception is a crash a hostile file can trigger, and this
harness exists to find those before a reviewer (or an attacker) does.

It found two on its first run (2026-12-12): a key statement whose
``kind`` was a list or dict raised ``TypeError`` out of bundle import
instead of being rejected, and an EPUB whose ZIP headers claimed an
unsupported version raised ``NotImplementedError`` out of the metadata
and reader extraction instead of ``MetadataError``/``EpubTextError``.

The harness is deterministic: same seed, same mutations, so a failure
reproduces exactly. The byte parsers are fuzzed coverage-guided: an
input that reaches a package line no earlier input for that parser
reached is kept in that parser's corpus and mutated again (sometimes
spliced with another kept input), so mutations build on the inputs
that got furthest into a parser instead of restarting from the seed
every time. Coverage is line coverage of this package only, measured
in-process; it proves the parsers refuse garbage without crashing,
not that they are correct. Run it with ``scripts/fuzz_parsers.py``.
"""

from __future__ import annotations

import io
import json
import random
import sys
import tempfile
from pathlib import Path
import zipfile
from dataclasses import dataclass, field

from .bundle import import_bundle
from .catalog import CatalogRecord, Collection
from .commons import verify_commons
from .epub_text import extract_epub_text
from .fetchlist import parse_fetch_list
from .holders import HolderStatement
from .notes import SignedNote
from .jpeg2000 import parse_codestream, parse_packets, unwrap_jp2
from .jpeg2000_decode import decode_jpeg2000
from .keystatements import KeyStatement
from .metadata import extract_epub_metadata, extract_pdf_metadata
from .node import Node
from .pdf_text import extract_pdf_text
from .peers import PeerAnnouncement, PeerDirectory, parse_directory
from .trust import parse_blocklist
from .work import Manifest


def _epub_seed() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>'
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles>'
            "</container>",
        )
        archive.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?>'
            '<package xmlns="http://www.idpf.org/2007/opf">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<dc:title>Seed</dc:title></metadata>"
            '<manifest><item id="c1" href="c1.xhtml" '
            'media-type="application/xhtml+xml"/>'
            '<item id="css" href="style.css" '
            'media-type="text/css"/></manifest>'
            '<spine><itemref idref="c1"/></spine></package>',
        )
        archive.writestr(
            "OEBPS/c1.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
            '<link rel="stylesheet" href="style.css"/></head><body>'
            '<p class="center">Hello world</p></body></html>',
        )
        # The stylesheet alignment parser is hostile-input surface
        # too; mutations of the seed must reach it.
        archive.writestr(
            "OEBPS/style.css",
            ".center { text-align: center; } "
            "@media print { p { text-align: left; } }",
        )
    return buffer.getvalue()


_PDF_SEED = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/Contents 4 0 R>>endobj\n"
    b"4 0 obj<</Length 20>>stream\nBT (Hi) Tj ET\nendstream endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF"
)

# A minimal well-formed codestream (8x8 gray, 5/3, no quantization,
# one tile-part) so mutations reach past SOC/SIZ into COD/QCD/SOT.
_JPEG2000_SEED = bytes.fromhex(
    "ff4f"                                            # SOC
    "ff510029" "0000" "00000008" "00000008" "00000000" "00000000"
    "00000008" "00000008" "00000000" "00000000" "0001" "070101"  # SIZ
    "ff52000c" "00" "00" "0001" "00" "02" "02" "02" "00" "01"    # COD
    "ff5c000a" "40" "50505050505050"                             # QCD
    "ff90000a" "0000" "00000011" "00" "01"                       # SOT
    "ff93" "000102"                                              # SOD + data
    "ffd9"                                                       # EOC
)

# Byte parsers: each must refuse garbage with ValueError (or a subclass
# such as MetadataError) and never raise anything else.
_BYTE_TARGETS = (
    ("verify_commons", verify_commons,
     b'{"format":"cypherlibrary-starter-commons/1"}'),
    ("parse_directory", parse_directory,
     b'{"format":"cypherlibrary-peer-directory/1"}'),
    ("parse_fetch_list", parse_fetch_list,
     b'{"format":"cypherlibrary-fetch-list/1","works":[]}'),
    ("extract_epub_metadata", extract_epub_metadata, None),  # EPUB seed
    ("extract_epub_text", extract_epub_text, None),  # EPUB seed
    ("extract_pdf_metadata", extract_pdf_metadata, _PDF_SEED),
    ("extract_pdf_text", extract_pdf_text, _PDF_SEED),
    ("parse_jpeg2000_header",
     lambda data: parse_codestream(unwrap_jp2(data).codestream),
     _JPEG2000_SEED),
    # Packet parsing under tight caps, like the decode target
    # below: parse_packets enforces its own header bounds before
    # allocating precinct/code-block state, and the fuzz target
    # tightens them further so a mutated SIZ claiming a large
    # image is refused in microseconds, not after building state
    # for it (defense in depth — either layer alone must hold).
    ("parse_jpeg2000_packets",
     lambda data: parse_packets(
         unwrap_jp2(data).codestream,
         parse_codestream(unwrap_jp2(data).codestream),
         max_dimension=200, max_pixels=10_000, max_packets=10_000,
         max_precinct_states=4_096, max_code_block_states=16_384),
     _JPEG2000_SEED),
    # Whole-image decoding under tight caps, so a mutated header
    # claiming a large image is refused before it is decoded.
    ("decode_jpeg2000",
     lambda data: decode_jpeg2000(
         data, max_pixels=10_000, max_dimension=200),
     _JPEG2000_SEED),
)

# Signed-object classes: verify()/validate() on an object whose fields
# came from hostile JSON must return False, never raise.
_OBJECT_CLASSES = (
    CatalogRecord, Collection, KeyStatement, PeerAnnouncement,
    PeerDirectory, HolderStatement, Manifest, SignedNote,
)

_HOSTILE_VALUES = (
    None, True, 0, -1, 10**30, 1.5, "", "x", "a" * 5000,
    "0" * 64, "0" * 128, [], {}, [1], {"a": 1},
)

_BUNDLE_KEYS = (
    "format", "work_id", "title", "author", "curator", "signature",
    "created_at", "works", "chunks", "size", "chunk_size",
    "chunk_count", "merkle_root", "record_id", "collection_id",
    "series", "version", "predecessor", "address", "expires_at",
    "kind", "successor", "reason", "name", "node_key", "label",
    "statement_id", "language", "tags", "license", "provenance",
)


@dataclass
class FuzzFailure:
    target: str
    error: str
    sample: bytes = b""


@dataclass
class FuzzReport:
    seed: int
    iterations: int
    failures: list[FuzzFailure] = field(default_factory=list)
    # Distinct package lines the byte parsers reached, and inputs the
    # coverage-guided corpus kept, summed over the byte parsers.
    coverage_lines: int = 0
    corpus_size: int = 0

    @property
    def ok(self) -> bool:
        return not self.failures


def _mutate(rng: random.Random, data: bytes,
            other: bytes | None = None) -> bytes:
    mutated = bytearray(data)
    for _ in range(rng.randint(1, 8)):
        if not mutated:
            break
        index = rng.randrange(len(mutated))
        operation = rng.randrange(5 if other else 4)
        if operation == 0:
            mutated[index] = rng.randrange(256)
        elif operation == 1:
            del mutated[index:index + rng.randint(1, 20)]
        elif operation == 2:
            mutated[index:index] = bytes(
                rng.randrange(256) for _ in range(rng.randint(1, 20)))
        elif operation == 3:
            mutated = mutated[:index]
        else:
            # Splice: a slice of another corpus input in place of a
            # slice of this one, combining whatever each reached.
            start = rng.randrange(len(other))
            piece = other[start:start + rng.randint(1, 40)]
            mutated[index:index + rng.randint(0, 20)] = piece
    return bytes(mutated)


_PACKAGE_DIR = str(Path(__file__).resolve().parent)
# Kept inputs per byte parser. Each kept input reached a line no
# earlier one did, so the corpus stays small in practice; the cap
# bounds memory on a long run whatever a parser does.
MAX_CORPUS_PER_PARSER = 256


def _run_traced(parser, data: bytes):
    """Run one parser under line tracing of this package only.

    Returns ``(error, lines)``: the exception it raised (or None)
    and the set of ``(file, line)`` in this package it executed,
    this module excluded. The previous trace function is restored,
    so a caller already tracing (a coverage tool) keeps its own.
    """
    lines: set[tuple[str, int]] = set()

    def tracer(frame, event, arg):
        filename = frame.f_code.co_filename
        if not filename.startswith(_PACKAGE_DIR) \
                or filename.endswith("fuzzing.py"):
            return None
        if event == "line":
            lines.add((filename, frame.f_lineno))
        return tracer

    previous = sys.gettrace()
    sys.settrace(tracer)
    try:
        parser(data)
        error = None
    except Exception as caught:  # noqa: BLE001 - classified by caller
        error = caught
    finally:
        sys.settrace(previous)
    return error, lines


def _fuzz_byte_targets(rng: random.Random, iterations: int,
                       report: FuzzReport) -> None:
    epub = _epub_seed()
    for name, parser, seed in _BYTE_TARGETS:
        seed = epub if seed is None else seed
        seen: set[str] = set()
        # Coverage-guided corpus: the seed first, then every mutant
        # that reached a package line no earlier input for this
        # parser reached. Mutants come from the corpus, not always
        # from the seed, so a mutation that got past a format check
        # is mutated further instead of thrown away.
        corpus = [seed]
        _, covered = _run_traced(parser, seed)
        for _ in range(iterations):
            parent = rng.choice(corpus)
            other = rng.choice(corpus) if len(corpus) > 1 else None
            data = _mutate(rng, parent, other)
            error, lines = _run_traced(parser, data)
            if not lines <= covered:
                covered |= lines
                if len(corpus) < MAX_CORPUS_PER_PARSER \
                        and data not in corpus:
                    corpus.append(data)
            if error is None or isinstance(error, ValueError):
                continue  # accepted, or the documented refusal
            label = f"{type(error).__name__}: {error}"[:160]
            if label not in seen:
                seen.add(label)
                report.failures.append(FuzzFailure(name, label, data))
        report.coverage_lines += len(covered)
        report.corpus_size += len(corpus)


def _fuzz_object_verify(rng: random.Random, iterations: int,
                        report: FuzzReport) -> None:
    for cls in _OBJECT_CLASSES:
        fields = list(cls.__dataclass_fields__)
        seen: set[str] = set()
        for _ in range(iterations):
            obj = cls.__new__(cls)
            for name in fields:
                setattr(obj, name, rng.choice(_HOSTILE_VALUES))
            for method in ("verify", "validate"):
                check = getattr(obj, method, None)
                if check is None:
                    continue
                try:
                    check()
                except Exception as error:  # noqa: BLE001
                    label = f"{method} {type(error).__name__}: {error}"[:160]
                    if label not in seen:
                        seen.add(label)
                        report.failures.append(
                            FuzzFailure(cls.__name__, label))


def _random_entry(rng: random.Random) -> dict:
    return {
        rng.choice(_BUNDLE_KEYS): (
            rng.choice(_HOSTILE_VALUES) if rng.random() < 0.7
            else [rng.choice(_HOSTILE_VALUES) for _ in range(3)])
        for _ in range(rng.randint(0, 10))
    }


def _fuzz_bundle_import(rng: random.Random, iterations: int,
                        report: FuzzReport) -> None:
    # A hostile bundle file must be imported with counted rejections,
    # never crash the import. Fewer rounds: each builds a fresh node.
    seen: set[str] = set()
    for _ in range(max(1, iterations // 10)):
        payload = {
            "format": "cypherlibrary-catalog-bundle/1",
            **{section: [_random_entry(rng) for _ in range(5)]
               for section in ("records", "collections", "manifests",
                               "peers", "key_statements", "holders")},
        }
        data = json.dumps(payload).encode()
        try:
            with tempfile.TemporaryDirectory() as folder:
                import_bundle(Node(folder), data)
        except ValueError:
            pass
        except Exception as error:  # noqa: BLE001
            label = f"{type(error).__name__}: {error}"[:160]
            if label not in seen:
                seen.add(label)
                report.failures.append(
                    FuzzFailure("import_bundle", label, data))


def _fuzz_blocklist(rng: random.Random, iterations: int,
                    report: FuzzReport) -> None:
    seen: set[str] = set()
    for _ in range(iterations):
        entry = _random_entry(rng)
        try:
            parse_blocklist(entry)
        except ValueError:
            pass
        except Exception as error:  # noqa: BLE001
            label = f"{type(error).__name__}: {error}"[:160]
            if label not in seen:
                seen.add(label)
                report.failures.append(
                    FuzzFailure("parse_blocklist", label,
                                json.dumps(entry).encode()))


def run_fuzz(seed: int = 42, iterations: int = 2000) -> FuzzReport:
    """Mutate each fuzz target ``iterations`` times (bundle import
    a tenth as often).

    Deterministic for a given seed. ``report.ok`` is True when every
    fuzzed parser refused the sampled garbage only in its
    documented way. Parsers not named as targets here — backup
    restore, relay, gateway/proxy replies, release verification,
    HTTP handling — are not fuzzed by this harness.
    """
    rng = random.Random(seed)
    report = FuzzReport(seed=seed, iterations=iterations)
    _fuzz_byte_targets(rng, iterations, report)
    _fuzz_object_verify(rng, iterations, report)
    _fuzz_blocklist(rng, iterations, report)
    _fuzz_bundle_import(rng, iterations, report)
    return report
