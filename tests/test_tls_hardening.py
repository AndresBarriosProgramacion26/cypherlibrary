"""Adversarial hardening of self-signed reuse (``serve --tls-auto``).

The reuse check once substring-searched openssl's printed SAN list,
so a certificate for ``example.com.evil.org`` / ``192.0.2.40`` was
accepted as covering ``example.com`` / ``192.0.2.4`` — serve claimed
coverage peers would then fail verification against — while an
equivalent IPv6 spelling was refused. A loosened key stayed
world-readable on reuse, the fingerprint read its file unbounded
(a FIFO would hang), and an openssl timeout escaped as a traceback.
Each test pins one of those shut.
"""

import os
import shutil
import stat
import subprocess

import pytest

from cypherlibrary import tls
from cypherlibrary.tls import (
    TlsConfigError,
    certificate_fingerprint,
    ensure_self_signed,
)

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None,
    reason="openssl is needed to generate test certificates",
)


def test_substring_dns_name_is_not_covered(tmp_path):
    ensure_self_signed(tmp_path / "data", ["example.com.evil.org"])
    with pytest.raises(TlsConfigError, match="does not cover"):
        ensure_self_signed(tmp_path / "data", ["example.com"])


def test_substring_ip_address_is_not_covered(tmp_path):
    ensure_self_signed(tmp_path / "data", ["192.0.2.40"])
    with pytest.raises(TlsConfigError, match="does not cover"):
        ensure_self_signed(tmp_path / "data", ["192.0.2.4"])


def test_equivalent_ipv6_spelling_is_covered(tmp_path):
    ensure_self_signed(tmp_path / "data", ["2001:db8::1"])
    # openssl prints the expanded uppercase form; the same address
    # in any spelling is the same SAN entry.
    _, _, generated = ensure_self_signed(
        tmp_path / "data",
        ["2001:0DB8:0000:0000:0000:0000:0000:0001"])
    assert not generated


def test_exact_names_still_reuse(tmp_path):
    cert, _, _ = ensure_self_signed(
        tmp_path / "data", ["shelf.example.org", "192.0.2.10"])
    before = cert.read_bytes()
    # Case and a trailing dot name the same DNS entry.
    _, _, generated = ensure_self_signed(
        tmp_path / "data", ["SHELF.example.org.", "192.0.2.10"])
    assert not generated
    assert cert.read_bytes() == before


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_loosened_key_and_folder_are_retightened_on_reuse(tmp_path):
    cert, key, _ = ensure_self_signed(tmp_path / "data")
    os.chmod(key, 0o666)
    os.chmod(cert.parent, 0o777)
    _, _, generated = ensure_self_signed(tmp_path / "data")
    assert not generated
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert stat.S_IMODE(cert.parent.stat().st_mode) == 0o700


def test_fingerprint_refuses_oversized_file(tmp_path):
    huge = tmp_path / "huge.pem"
    huge.write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(TlsConfigError, match="too large"):
        certificate_fingerprint(huge)


@pytest.mark.skipif(
    not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs")
def test_fingerprint_refuses_fifo_instead_of_hanging(tmp_path):
    fifo = tmp_path / "cert.pem"
    os.mkfifo(fifo)
    with pytest.raises(TlsConfigError, match="not a regular file"):
        certificate_fingerprint(fifo)


@pytest.mark.skipif(
    not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs")
def test_fifo_at_key_path_is_named_not_half_a_pair(tmp_path):
    cert, key, _ = ensure_self_signed(tmp_path / "data")
    key.unlink()
    os.mkfifo(key)
    with pytest.raises(TlsConfigError, match="not a regular file"):
        ensure_self_signed(tmp_path / "data")
    assert cert.exists()  # nothing overwritten


def _timeout(*_args, **_kwargs):
    raise subprocess.TimeoutExpired(cmd="openssl", timeout=30)


def test_openssl_timeout_on_reuse_is_a_named_refusal(
        tmp_path, monkeypatch):
    ensure_self_signed(tmp_path / "data")
    monkeypatch.setattr(tls.subprocess, "run", _timeout)
    with pytest.raises(TlsConfigError, match="timed out"):
        ensure_self_signed(tmp_path / "data")


def test_openssl_timeout_on_generation_is_a_named_refusal(
        tmp_path, monkeypatch):
    monkeypatch.setattr(tls.subprocess, "run", _timeout)
    with pytest.raises(TlsConfigError, match="timed out"):
        ensure_self_signed(tmp_path / "data")
    # No half-written pair is left for a later serve to reuse.
    folder = tmp_path / "data" / "tls"
    assert not (folder / "cert.pem").exists()
    assert not (folder / "key.pem").exists()
