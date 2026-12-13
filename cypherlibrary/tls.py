"""TLS for peer links: encrypted serving and pinned trust.

Sync over plain HTTP leaves the catalog and every chunk readable (and
the reader's interest visible) to anyone on the path. Content itself
is already hash-verified and catalog records are signed, so a network
attacker cannot forge a work — but they can watch who fetches what.
TLS closes that gap when the serving shelf presents a certificate.

Two serving situations are supported, deliberately without a
"skip verification" mode:

- The shelf has a certificate for its name from a public authority.
  Peers sync to its ``https://`` address and verification uses the
  system trust store, exactly as a browser would.
- The shelf has no public name (a home volunteer). It serves with a
  self-signed certificate and peers pin that certificate file with
  ``--tls-ca``: verification then trusts *only* that anchor, so a
  different self-signed certificate for the same address is refused.

Requesting TLS and failing to load the certificate is an error, never
a silent fall back to plain HTTP — a volunteer who asked for an
encrypted shelf must not end up serving a readable one unknowingly.
"""

from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import shutil
import ssl
import subprocess
import tempfile
from pathlib import Path


class TlsConfigError(ValueError):
    """TLS was requested but the certificate material cannot be used.
    Raised before anything is served or dialed."""


def server_context(
    certfile: str | Path | None, keyfile: str | Path | None
) -> ssl.SSLContext:
    """A TLS server context from a certificate chain and private key.

    Both files are required together. The private key stays on the
    serving machine; it is read by the TLS stack and never copied,
    logged, or synced anywhere by this library.
    """
    if not certfile or not keyfile:
        raise TlsConfigError(
            "TLS serving needs both a certificate file and a private "
            "key file (--tls-cert and --tls-key together)"
        )
    for label, path in (("certificate", certfile), ("private key", keyfile)):
        if not Path(path).is_file():
            raise TlsConfigError(f"TLS {label} file not found: {path}")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        context.load_cert_chain(certfile=str(certfile), keyfile=str(keyfile))
    except (ssl.SSLError, OSError, ValueError) as error:
        raise TlsConfigError(
            f"could not load TLS certificate/key ({certfile}, "
            f"{keyfile}): {error}"
        ) from None
    return context


def client_context(ca_file: str | Path | None = None) -> ssl.SSLContext:
    """A TLS client context that always verifies the peer.

    With ``ca_file``, only that trust anchor is accepted (pinning a
    shelf's self-signed certificate); without it, the system trust
    store decides. There is no unverified mode: encryption without
    authentication would let any network attacker impersonate the
    shelf and watch the same traffic TLS was meant to hide.
    """
    if ca_file is not None and not Path(ca_file).is_file():
        raise TlsConfigError(f"TLS CA file not found: {ca_file}")
    try:
        context = ssl.create_default_context(
            cafile=str(ca_file) if ca_file is not None else None
        )
    except (ssl.SSLError, OSError, ValueError) as error:
        raise TlsConfigError(
            f"could not load TLS CA file ({ca_file}): {error}"
        ) from None
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


# --- Self-signed serving material, generated on request ---------------
#
# Requiring a volunteer to mint a certificate by hand before their
# shelf can serve encrypted is why plain HTTP stays the path of least
# resistance. ``serve --tls-auto`` removes that step: the shelf keeps
# a self-signed certificate under its own data directory, generated
# once and reused, so peers pin one stable certificate file. This is
# still an explicit operator choice (the address peers dial changes
# from http:// to https://, and they need the pin), and every failure
# here is closed: no openssl, a half-present pair, an expired
# certificate, or a name the certificate does not cover all refuse to
# serve rather than silently serving plain or unverifiable TLS.

TLS_DIR_NAME = "tls"
TLS_CERT_NAME = "cert.pem"
TLS_KEY_NAME = "key.pem"
# Long enough that a home shelf is not re-pinned every season, short
# enough that a forgotten key does not authenticate forever.
TLS_AUTO_DAYS = 825
# Always covered, so the same certificate works for a loopback check
# and for the names/addresses the operator adds with --tls-name.
_TLS_AUTO_BASE_SANS = ("DNS:localhost", "IP:127.0.0.1", "IP:::1")
_DNS_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _validate_tls_name(name: str) -> str:
    """One --tls-name value as a subjectAltName entry.

    Names go into an openssl extension string, so anything that could
    smuggle a second entry (commas, spaces, ``=``) or a wildcard is
    refused here, before any command runs.
    """
    candidate = (name or "").strip()
    if not candidate or len(candidate) > 253:
        raise TlsConfigError(f"invalid --tls-name: {name!r}")
    try:
        return f"IP:{ipaddress.ip_address(candidate)}"
    except ValueError:
        pass
    lowered = candidate.lower().rstrip(".")
    labels = lowered.split(".")
    if not lowered or any(
        not _DNS_LABEL.match(label) for label in labels
    ):
        raise TlsConfigError(
            f"invalid --tls-name {name!r}: give a DNS name or an IP "
            "address (no wildcards, ports, or URLs)"
        )
    return f"DNS:{lowered}"


def certificate_fingerprint(certfile: str | Path) -> str:
    """SHA-256 fingerprint of a PEM certificate, colon-separated hex.

    The operator can read this to a peer over a channel they already
    trust; the peer compares it with the certificate file they were
    handed before pinning it with ``sync --tls-ca``.
    """
    try:
        pem = Path(certfile).read_text(encoding="utf-8")
        der = ssl.PEM_cert_to_DER_cert(pem)
    except (OSError, ValueError) as error:
        raise TlsConfigError(
            f"could not read TLS certificate ({certfile}): {error}"
        ) from None
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def _openssl() -> str:
    found = shutil.which("openssl")
    if found is None:
        raise TlsConfigError(
            "--tls-auto needs the openssl command to generate a "
            "self-signed certificate, and it was not found; install "
            "openssl or serve with --tls-cert/--tls-key instead. "
            "Refusing to fall back to plain HTTP."
        )
    return found


def _check_existing(cert: Path, key: Path, sans: list[str]) -> None:
    """An existing pair is reused only if it loads, is unexpired, and
    covers every name the operator asked for this time."""
    server_context(cert, key)  # raises TlsConfigError when unusable
    openssl = _openssl()
    expired = subprocess.run(
        [openssl, "x509", "-in", str(cert), "-noout", "-checkend", "0"],
        capture_output=True, text=True, timeout=30,
    )
    if expired.returncode != 0:
        raise TlsConfigError(
            f"the shelf's self-signed certificate ({cert}) has "
            "expired; delete the tls folder in the data directory "
            "and serve with --tls-auto again to generate a new one, "
            "then share the new certificate file with peers so they "
            "can re-pin it"
        )
    if sans:
        shown = subprocess.run(
            [openssl, "x509", "-in", str(cert), "-noout",
             "-ext", "subjectAltName"],
            capture_output=True, text=True, timeout=30,
        )
        covered = shown.stdout.replace("IP Address:", "IP:")
        missing = [san for san in sans if san not in covered]
        if shown.returncode != 0 or missing:
            raise TlsConfigError(
                "the shelf's existing self-signed certificate does "
                f"not cover {', '.join(missing) or 'the requested names'}; "
                "delete the tls folder in the data directory and "
                "serve with --tls-auto --tls-name again to generate "
                "one that does, then share the new certificate file "
                "with peers so they can re-pin it"
            )


def ensure_self_signed(
    data_dir: str | Path, names: list[str] | tuple[str, ...] = ()
) -> tuple[Path, Path, bool]:
    """The shelf's self-signed (cert, key, generated_now).

    Generated once under ``<data_dir>/tls/`` (key owner-only) with
    SANs for localhost/loopback plus ``names`` — the public name or
    address peers will dial, which verification checks. Reused on
    later serves so the pin peers hold stays valid. A half-present
    pair, a symlinked tls folder/file, or an unusable/expired pair
    fails closed instead of overwriting material peers may pin.
    """
    sans = [_validate_tls_name(name) for name in names]
    folder = Path(data_dir) / TLS_DIR_NAME
    cert = folder / TLS_CERT_NAME
    key = folder / TLS_KEY_NAME
    for path in (folder, cert, key):
        if path.is_symlink():
            raise TlsConfigError(
                f"refusing to use symlinked TLS path: {path}"
            )
    have_cert, have_key = cert.is_file(), key.is_file()
    if have_cert and have_key:
        _check_existing(cert, key, sans)
        return cert, key, False
    if have_cert != have_key:
        raise TlsConfigError(
            f"only one of {cert} / {key} exists; refusing to "
            "overwrite half a certificate pair — remove the tls "
            "folder to generate a fresh pair (peers will need the "
            "new certificate file to re-pin)"
        )
    openssl = _openssl()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass  # best effort; the key file itself is locked down below
    all_sans = list(_TLS_AUTO_BASE_SANS) + [
        san for san in sans if san not in _TLS_AUTO_BASE_SANS
    ]
    # Generate beside the destination and rename, so an interrupted
    # run never leaves a half-written pair that later serves reuse.
    tmp_cert = tmp_key = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=folder, prefix=".cert-", delete=False
        ) as handle:
            tmp_cert = Path(handle.name)
        with tempfile.NamedTemporaryFile(
            dir=folder, prefix=".key-", delete=False
        ) as handle:
            tmp_key = Path(handle.name)
        os.chmod(tmp_key, 0o600)
        result = subprocess.run(
            [
                openssl, "req", "-x509",
                "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                "-keyout", str(tmp_key), "-out", str(tmp_cert),
                "-days", str(TLS_AUTO_DAYS), "-nodes",
                "-subj", "/CN=cypherlibrary shelf",
                "-addext", "subjectAltName=" + ",".join(all_sans),
                "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,digitalSignature,"
                           "keyEncipherment,keyCertSign",
                "-addext", "extendedKeyUsage=serverAuth",
            ],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            detail = (result.stderr or "").strip().splitlines()
            raise TlsConfigError(
                "openssl could not generate a self-signed "
                "certificate"
                + (f": {detail[-1]}" if detail else "")
                + "; refusing to fall back to plain HTTP"
            )
        server_context(tmp_cert, tmp_key)  # prove it loads before keeping
        os.replace(tmp_key, key)
        os.replace(tmp_cert, cert)
        tmp_cert = tmp_key = None
        os.chmod(key, 0o600)
    finally:
        for leftover in (tmp_cert, tmp_key):
            if leftover is not None:
                leftover.unlink(missing_ok=True)
    return cert, key, True
