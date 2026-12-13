"""Regression tests for crashes the mutation fuzzer found, plus a
small deterministic fuzz run so the harness itself stays exercised.

Found 2026-12-12, first fuzz run:
- a key statement whose ``kind`` was a list/dict (hostile JSON) raised
  TypeError out of bundle import instead of being counted rejected;
- an EPUB whose ZIP headers claimed an unsupported version raised
  NotImplementedError out of metadata/reader extraction instead of
  MetadataError/EpubTextError, crashing callers that catch ValueError.
"""

import io
import json
import zipfile

import pytest

from cypherlibrary.bundle import import_bundle
from cypherlibrary.epub_text import EpubTextError, extract_epub_text
from cypherlibrary.fuzzing import _run_traced, run_fuzz
from cypherlibrary.keystatements import KeyStatement
from cypherlibrary.metadata import MetadataError, extract_epub_metadata
from cypherlibrary.node import Node


@pytest.mark.parametrize("kind", [[], {}, ["revoke"], {"kind": "revoke"}])
def test_unhashable_key_statement_kind_is_refused_not_a_crash(kind):
    statement = KeyStatement(curator="0" * 64, kind=kind)
    assert statement.validate() is False
    assert statement.verify() is False


@pytest.mark.parametrize("kind", [[], {}])
def test_bundle_with_unhashable_kind_counts_rejection(tmp_path, kind):
    payload = {
        "format": "cypherlibrary-catalog-bundle/1",
        "key_statements": [{"kind": kind, "curator": "0" * 64}],
    }
    report = import_bundle(Node(str(tmp_path)),
                           json.dumps(payload).encode())
    assert report["key_statements"] == 0
    assert report["rejected"] == 1


def _epub_with_unsupported_zip_version() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
    data = bytearray(buffer.getvalue())
    # Local-header "version needed to extract" (offset 4): claim a
    # version zipfile does not support, as a hostile file can.
    data[4] = 99
    data[5] = 9
    return bytes(data)


def test_unsupported_zip_version_is_metadata_error_not_crash():
    with pytest.raises(MetadataError):
        extract_epub_metadata(_epub_with_unsupported_zip_version())


def test_unsupported_zip_version_is_epub_text_error_not_crash():
    with pytest.raises(EpubTextError):
        extract_epub_text(_epub_with_unsupported_zip_version())


def test_deterministic_fuzz_run_finds_no_crashes():
    report = run_fuzz(seed=42, iterations=300)
    assert report.ok, [
        f"{failure.target}: {failure.error}"
        for failure in report.failures
    ]


def test_coverage_guided_corpus_grows_beyond_the_seeds():
    # Seven byte parsers, one seed each: a corpus larger than that
    # means mutants that reached new lines were kept for further
    # mutation, and the report says how much of the package the
    # byte parsers reached.
    report = run_fuzz(seed=42, iterations=300)
    assert report.ok
    assert report.corpus_size > 7
    assert report.coverage_lines > 0


def test_coverage_guided_run_is_deterministic():
    first = run_fuzz(seed=7, iterations=200)
    second = run_fuzz(seed=7, iterations=200)
    assert first.coverage_lines == second.coverage_lines
    assert first.corpus_size == second.corpus_size
    assert first.failures == second.failures == []


def test_traced_run_restores_the_previous_tracer():
    import sys

    def parser(data):
        raise ValueError("refused")

    assert sys.gettrace() is None
    error, lines = _run_traced(parser, b"x")
    assert isinstance(error, ValueError)
    assert lines == set()  # the parser is not package code
    assert sys.gettrace() is None
