"""Self-signed serving material on request (``serve --tls-auto``).

Minting a certificate by hand was the step between a home volunteer
and encrypted serving. The shelf now generates one once, keeps it in
its data directory, and reuses it so the pin peers hold stays valid.
The properties under test: the generated pair actually serves HTTPS
that a peer pinning the certificate file can sync from, reuse is
stable, names peers dial are covered (and hostile names refused),
and every broken state — half a pair, expired, symlinked, no
openssl — fails closed instead of serving plain or unverifiable TLS.
"""

import os
import shutil
import stat
import subprocess

import pytest

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.cli import main as cli_main
from cypherlibrary.tls import (
    TlsConfigError,
    certificate_fingerprint,
    ensure_self_signed,
    server_context,
)

DATA = b"a work served with a generated certificate " * 20

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None,
    reason="openssl is needed to generate test certificates",
)


def test_generated_pair_serves_https_a_pinning_peer_can_sync(tmp_path):
    cert, key, generated = ensure_self_signed(tmp_path / "data")
    assert generated
    assert cert.parent.name == "tls"
    if os.name == "posix":
        assert stat.S_IMODE(key.stat().st_mode) == 0o600

    node = Node(name="auto-shelf")
    record = node.add_work(DATA, Identity.generate(), title="Auto")
    server, url = serve_in_thread(
        node, tls_context=server_context(cert, key))
    try:
        assert url.startswith("https://")
        reader = Node(name="reader")
        report = reader.sync_from_url(url, tls_ca=cert)
        assert report["works"] == 1
        assert reader.get_work(record.work_id) == DATA
        # Still no unverified mode: without the pin it is refused.
        with pytest.raises(Exception):
            Node(name="unpinned").sync_from_url(url)
    finally:
        server.shutdown()
        server.server_close()


def test_second_serve_reuses_the_same_certificate(tmp_path):
    cert, key, _ = ensure_self_signed(tmp_path / "data")
    before = cert.read_bytes()
    cert2, key2, generated = ensure_self_signed(tmp_path / "data")
    assert not generated
    assert (cert2, key2) == (cert, key)
    assert cert.read_bytes() == before  # the pin peers hold stays valid


def test_requested_names_are_covered_and_rechecked(tmp_path):
    cert, _, _ = ensure_self_signed(
        tmp_path / "data", ["Shelf.Example.org", "192.0.2.10"])
    shown = subprocess.run(
        ["openssl", "x509", "-in", str(cert), "-noout",
         "-ext", "subjectAltName"],
        check=True, capture_output=True, text=True).stdout
    assert "DNS:shelf.example.org" in shown
    assert "192.0.2.10" in shown
    assert "DNS:localhost" in shown
    # Same names again: reuse. A new name the pair does not cover:
    # refused with the remedy, never silently served unverifiable.
    ensure_self_signed(tmp_path / "data", ["shelf.example.org"])
    with pytest.raises(TlsConfigError, match="does not cover"):
        ensure_self_signed(tmp_path / "data", ["other.example.org"])


@pytest.mark.parametrize("name", [
    "", "  ", "*.example.org", "shelf.example.org:8788",
    "https://shelf.example.org", "a.example.org,DNS:evil.example",
    "under_score.example", "-leading.example", "white space.example",
    "x" * 254,
])
def test_hostile_or_malformed_names_are_refused(tmp_path, name):
    with pytest.raises(TlsConfigError):
        ensure_self_signed(tmp_path / "data", [name])
    assert not (tmp_path / "data" / "tls").exists()


def test_half_a_pair_is_never_overwritten(tmp_path):
    folder = tmp_path / "data" / "tls"
    folder.mkdir(parents=True)
    (folder / "cert.pem").write_text("someone's pin\n", encoding="utf-8")
    with pytest.raises(TlsConfigError, match="only one of"):
        ensure_self_signed(tmp_path / "data")
    assert (folder / "cert.pem").read_text(encoding="utf-8") == \
        "someone's pin\n"


def test_expired_certificate_refuses_with_the_remedy(tmp_path):
    folder = tmp_path / "data" / "tls"
    folder.mkdir(parents=True)
    # Mint a certificate that expired in 2020: `openssl ca` is the
    # route that accepts explicit past dates.
    subprocess.run(
        ["openssl", "req", "-newkey", "ec",
         "-pkeyopt", "ec_paramgen_curve:P-256",
         "-keyout", str(folder / "key.pem"),
         "-out", str(folder / "req.csr"), "-nodes",
         "-subj", "/CN=expired"],
        check=True, capture_output=True)
    subprocess.run(
        ["openssl", "x509", "-req", "-in", str(folder / "req.csr"),
         "-signkey", str(folder / "key.pem"),
         "-out", str(folder / "ca.pem"), "-days", "3650"],
        check=True, capture_output=True)
    (folder / "index.txt").touch()
    (folder / "serial").write_text("1000\n", encoding="utf-8")
    (folder / "ca.cnf").write_text(
        "[ca]\ndefault_ca=CA_default\n[CA_default]\n"
        f"database={folder / 'index.txt'}\n"
        f"serial={folder / 'serial'}\n"
        f"new_certs_dir={folder}\n"
        f"private_key={folder / 'key.pem'}\n"
        f"certificate={folder / 'ca.pem'}\n"
        "default_md=sha256\npolicy=policy_any\n"
        "[policy_any]\ncommonName=supplied\n",
        encoding="utf-8")
    subprocess.run(
        ["openssl", "ca", "-batch", "-config", str(folder / "ca.cnf"),
         "-in", str(folder / "req.csr"),
         "-out", str(folder / "cert.pem"),
         "-startdate", "20200101000000Z",
         "-enddate", "20200102000000Z", "-selfsign"],
        check=True, capture_output=True)
    for leftover in ("req.csr", "ca.pem", "ca.cnf", "index.txt",
                     "serial", "index.txt.attr", "1000.pem"):
        (folder / leftover).unlink(missing_ok=True)
    with pytest.raises(TlsConfigError, match="expired"):
        ensure_self_signed(tmp_path / "data")


def test_symlinked_tls_folder_is_refused(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "tls").symlink_to(elsewhere)
    with pytest.raises(TlsConfigError, match="symlinked"):
        ensure_self_signed(tmp_path / "data")


def test_missing_openssl_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    with pytest.raises(TlsConfigError, match="openssl"):
        ensure_self_signed(tmp_path / "data")


def test_fingerprint_is_stable_and_well_formed(tmp_path):
    cert, _, _ = ensure_self_signed(tmp_path / "data")
    fingerprint = certificate_fingerprint(cert)
    assert fingerprint == certificate_fingerprint(cert)
    parts = fingerprint.split(":")
    assert len(parts) == 32
    assert all(len(part) == 2 for part in parts)
    garbage = tmp_path / "garbage.pem"
    garbage.write_text("not a certificate\n", encoding="utf-8")
    with pytest.raises(TlsConfigError):
        certificate_fingerprint(garbage)


def test_cli_tls_auto_conflicts_are_refused(tmp_path, capsys):
    data = str(tmp_path / "data")
    assert cli_main(["--data", data, "serve", "--tls-auto",
                     "--tls-cert", "c.pem", "--tls-key", "k.pem"]) == 1
    assert "cannot be combined" in capsys.readouterr().err
    assert cli_main(["--data", data, "serve",
                     "--tls-name", "shelf.example.org"]) == 1
    assert "only applies" in capsys.readouterr().err
    assert cli_main(["--data", data, "serve", "--tls-auto",
                     "--tls-name", "*.example.org"]) == 1
    assert "Refused to serve" in capsys.readouterr().err
