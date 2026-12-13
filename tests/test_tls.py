"""Encrypted peer links (v0.3): TLS serving and pinned trust.

A shelf can serve over HTTPS with its own certificate; peers verify
against the system trust store, or pin a self-signed certificate with
``tls_ca``. The properties under test: sync works end to end over
TLS, an unpinned self-signed shelf is refused (no silent unverified
mode), a wrong pin is refused, and asking to serve with unusable
certificate material fails instead of falling back to plain HTTP.
"""

import shutil
import ssl
import subprocess

import pytest

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.cli import main as cli_main
from cypherlibrary.tls import TlsConfigError, client_context, server_context

DATA = b"a work that travels encrypted " * 20

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None,
    reason="openssl is needed to mint throwaway test certificates",
)


def mint_certificate(directory, name):
    """A self-signed certificate for 127.0.0.1, as a home volunteer
    with no public name would serve."""
    cert = directory / f"{name}.crt"
    key = directory / f"{name}.key"
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", str(key), "-out", str(cert),
            "-days", "2", "-nodes",
            "-subj", "/CN=127.0.0.1",
            "-addext", "subjectAltName=IP:127.0.0.1",
        ],
        check=True, capture_output=True,
    )
    return cert, key


@pytest.fixture()
def shelf(tmp_path):
    node = Node(name="tls-shelf")
    record = node.add_work(DATA, Identity.generate(), title="Encrypted")
    cert, key = mint_certificate(tmp_path, "shelf")
    server, url = serve_in_thread(
        node, tls_context=server_context(cert, key))
    yield node, record, cert, key, url
    server.shutdown()
    server.server_close()


def test_sync_over_https_with_pinned_certificate(shelf):
    _, record, cert, _, url = shelf
    assert url.startswith("https://")
    reader = Node(name="reader")
    report = reader.sync_from_url(url, tls_ca=cert)
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == DATA


def test_unpinned_self_signed_shelf_is_refused(shelf):
    # No tls_ca: system trust does not include this shelf, and there
    # is no unverified fallback.
    _, _, _, _, url = shelf
    reader = Node(name="reader")
    with pytest.raises(Exception):
        reader.sync_from_url(url)
    assert reader.stats()["works_held"] == 0


def test_wrong_pin_is_refused(shelf, tmp_path):
    _, _, _, _, url = shelf
    other_cert, _ = mint_certificate(tmp_path, "other")
    reader = Node(name="reader")
    with pytest.raises(Exception):
        reader.sync_from_url(url, tls_ca=other_cert)
    assert reader.stats()["works_held"] == 0


def test_plain_http_to_tls_shelf_gets_nothing(shelf):
    _, _, _, _, url = shelf
    reader = Node(name="reader")
    with pytest.raises(Exception):
        reader.sync_from_url(url.replace("https://", "http://"), timeout=3)
    assert reader.stats()["works_held"] == 0


def test_server_context_requires_both_files(tmp_path):
    cert, key = mint_certificate(tmp_path, "shelf")
    with pytest.raises(TlsConfigError):
        server_context(cert, None)
    with pytest.raises(TlsConfigError):
        server_context(None, key)
    with pytest.raises(TlsConfigError):
        server_context(tmp_path / "missing.crt", key)
    with pytest.raises(TlsConfigError):
        server_context(cert, tmp_path / "missing.key")


def test_server_context_refuses_garbage_and_mismatched_key(tmp_path):
    cert, _ = mint_certificate(tmp_path, "one")
    _, other_key = mint_certificate(tmp_path, "two")
    garbage = tmp_path / "garbage.pem"
    garbage.write_text("not a certificate\n", encoding="utf-8")
    with pytest.raises(TlsConfigError):
        server_context(garbage, other_key)
    with pytest.raises(TlsConfigError):
        server_context(cert, other_key)


def test_client_context_always_verifies(tmp_path):
    cert, _ = mint_certificate(tmp_path, "shelf")
    for context in (client_context(), client_context(cert)):
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    with pytest.raises(TlsConfigError):
        client_context(tmp_path / "missing.crt")
    garbage = tmp_path / "garbage.pem"
    garbage.write_text("not a certificate\n", encoding="utf-8")
    with pytest.raises(TlsConfigError):
        client_context(garbage)


def test_serve_with_bad_tls_material_fails_closed(tmp_path):
    node = Node(name="shelf", path=tmp_path / "data")
    with pytest.raises(TlsConfigError):
        node.serve(port=0, tls_cert=tmp_path / "missing.crt",
                   tls_key=tmp_path / "missing.key")
    with pytest.raises(TlsConfigError):
        node.serve(port=0, tls_cert="only-cert.pem")


def test_cli_serve_tls_flags_must_come_together(tmp_path, capsys):
    result = cli_main([
        "--data", str(tmp_path / "data"), "serve",
        "--tls-cert", "cert.pem",
    ])
    assert result == 1
    assert "together" in capsys.readouterr().err


def test_proxy_opener_carries_pinned_context(tmp_path):
    # TLS inside the SOCKS5 tunnel verifies with the same pinned
    # anchor as a direct connection.
    import urllib.request

    from cypherlibrary.socks import make_proxy_opener

    cert, _ = mint_certificate(tmp_path, "shelf")
    context = client_context(cert)
    opener = make_proxy_opener(
        "socks5://127.0.0.1:9050", tls_context=context)
    https_handlers = [
        handler for handler in opener.handlers
        if isinstance(handler, urllib.request.HTTPSHandler)
    ]
    assert https_handlers
    assert https_handlers[0]._context is context


def test_cli_sync_refuses_bad_tls_ca_before_dialing(tmp_path, capsys):
    result = cli_main([
        "--data", str(tmp_path / "data"), "sync",
        "https://127.0.0.1:1", "--tls-ca", str(tmp_path / "missing.crt"),
    ])
    assert result == 1
    assert "Refused --tls-ca" in capsys.readouterr().err
