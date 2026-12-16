"""The unsigned native package (.deb): deterministic, verifiable, honest.

The signed-installer milestone's buildable half. These tests pin:
same tree = identical bytes, the ar/control/data structure a real
package manager expects, the installed layout (single-file app,
launchers, desktop entry, no maintainer scripts), and verification
refusing hostile or tampered packages without installing anything.
"""

import hashlib
import io
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from cypherlibrary import __version__, debpackage
from cypherlibrary.debpackage import DebError, build_deb, verify_deb

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("deb")
    report = build_deb(ROOT, out)
    return Path(report.package), Path(report.checksum_file), report


def ar_members(raw: bytes) -> dict[str, bytes]:
    problems: list[str] = []
    members = debpackage._parse_ar(raw, problems)
    assert problems == []
    return members


def tar_files(raw: bytes) -> dict[str, tuple[bytes, int, bool]]:
    problems: list[str] = []
    members = debpackage._parse_tar_gz(raw, "test", problems)
    assert problems == []
    return members


def test_build_is_deterministic_and_refuses_overwrite(built, tmp_path):
    package, checksum, report = built
    again = build_deb(ROOT, tmp_path)
    assert Path(again.package).read_bytes() == package.read_bytes()
    assert again.package_sha256 == report.package_sha256
    assert hashlib.sha256(package.read_bytes()).hexdigest() == report.package_sha256
    assert checksum.read_text() == f"{report.package_sha256}  {package.name}\n"
    assert package.name == f"cypherlibrary_{__version__}_all.deb"
    with pytest.raises(DebError, match="refusing to overwrite"):
        build_deb(ROOT, package.parent)


def test_ar_structure_is_exactly_the_debian_three(built):
    package, _, _ = built
    raw = package.read_bytes()
    assert raw.startswith(b"!<arch>\n")
    members = ar_members(raw)
    assert list(members) == ["debian-binary", "control.tar.gz", "data.tar.gz"]
    assert members["debian-binary"] == b"2.0\n"
    # Fixed ar headers: no build time, owner, or host leaks in.
    offset = len(b"!<arch>\n")
    while offset < len(raw):
        header = raw[offset:offset + 60]
        assert header[16:28].strip() == b"0"  # mtime
        assert header[28:34].strip() == b"0"  # uid
        assert header[34:40].strip() == b"0"  # gid
        size = int(header[48:58])
        offset += 60 + size + (size % 2)
    assert offset == len(raw)


def test_control_declares_python_and_no_maintainer_scripts(built):
    package, _, _ = built
    control = tar_files(ar_members(package.read_bytes())["control.tar.gz"])
    assert set(control) == {"control", "md5sums"}
    text = control["control"][0].decode("utf-8")
    assert "Package: cypherlibrary\n" in text
    assert f"Version: {__version__}\n" in text
    assert "Architecture: all\n" in text
    assert "Depends: python3 (>= 3.10)\n" in text
    for script in ("preinst", "postinst", "prerm", "postrm"):
        assert script not in control


def test_installed_layout_is_clickable_reader_plus_command(built):
    package, _, _ = built
    data = tar_files(ar_members(package.read_bytes())["data.tar.gz"])
    files = {name: value for name, value in data.items() if not value[2]}
    assert set(files) == set(debpackage._FILE_MODES)
    for name, (_, mode, _) in files.items():
        assert mode == debpackage._FILE_MODES[name], name
    desktop = files["usr/share/applications/cypherlibrary.desktop"][0].decode()
    assert "Type=Application" in desktop
    assert "Name=CypherLibrary (LIV)" in desktop
    assert "Exec=/usr/bin/cypherlibrary-reader" in desktop
    assert "Terminal=false" in desktop
    reader = files["usr/bin/cypherlibrary-reader"][0].decode()
    assert "read --open" in reader
    assert ".local/share" in reader  # per-user shelf, never root-owned data
    launcher = files["usr/bin/cypherlibrary"][0].decode()
    assert "/usr/lib/cypherlibrary/cypherlibrary.pyz" in launcher
    assert '"$@"' in launcher


def test_installed_app_is_byte_identical_to_the_zipapp_build(built, tmp_path):
    package, _, _ = built
    data = tar_files(ar_members(package.read_bytes())["data.tar.gz"])
    installed = data["usr/lib/cypherlibrary/cypherlibrary.pyz"][0]
    output = tmp_path / "cypherlibrary.pyz"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), str(output)],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert installed == output.read_bytes()
    # And the installed copy actually runs on a bare interpreter.
    extracted = tmp_path / "installed.pyz"
    extracted.write_bytes(installed)
    run = subprocess.run(
        [sys.executable, str(extracted), "--version"],
        capture_output=True, text=True, cwd=tmp_path, timeout=120,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == f"cypherlibrary {__version__}"


def test_verify_accepts_the_built_package(built):
    package, checksum, _ = built
    report = verify_deb(package, checksum)
    assert report.ok, report.problems
    assert report.version == __version__
    assert report.files == len(debpackage._FILE_MODES)
    assert verify_deb(package).ok


def _rewrite(package: Path, tmp_path: Path, mutate) -> Path:
    members = ar_members(package.read_bytes())
    mutate(members)
    raw = debpackage._AR_MAGIC + b"".join(
        debpackage._ar_member(name, members[name])
        for name in ("debian-binary", "control.tar.gz", "data.tar.gz")
        if name in members
    )
    target = tmp_path / package.name
    target.write_bytes(raw)
    return target


def test_verify_refuses_tampered_installed_file(built, tmp_path):
    package, _, _ = built

    def tamper(members):
        data = tar_files(members["data.tar.gz"])
        files = {n: v[0] for n, v in data.items() if not v[2]}
        files["usr/bin/cypherlibrary"] = b"#!/bin/sh\necho pwned\n"
        members["data.tar.gz"] = debpackage._tar_gz(
            debpackage._with_directories(files)
        )

    report = verify_deb(_rewrite(package, tmp_path, tamper))
    assert not report.ok
    assert any("md5 mismatch" in p or "template" in p for p in report.problems)


def test_verify_refuses_extra_ar_member_and_bad_debian_binary(built, tmp_path):
    package, _, _ = built
    raw = package.read_bytes() + debpackage._ar_member("postinst", b"evil\n")
    extra = tmp_path / package.name
    extra.write_bytes(raw)
    report = verify_deb(extra)
    assert not report.ok
    assert any("ar members are not exactly" in p for p in report.problems)

    def bad_version(members):
        members["debian-binary"] = b"3.0\n"

    report = verify_deb(_rewrite(package, tmp_path, bad_version))
    assert not report.ok
    assert any("debian-binary is not 2.0" in p for p in report.problems)


def test_verify_refuses_traversal_and_maintainer_script(built, tmp_path):
    package, _, _ = built

    def traversal(members):
        members["data.tar.gz"] = debpackage._tar_gz([
            ("../escape", b"x", 0o644, False),
            ("/absolute", b"x", 0o644, False),
        ])

    report = verify_deb(_rewrite(package, tmp_path, traversal))
    assert not report.ok
    assert any("escapes the install root" in p for p in report.problems)

    def script(members):
        control = tar_files(members["control.tar.gz"])
        members["control.tar.gz"] = debpackage._tar_gz([
            ("./control", control["control"][0], 0o644, False),
            ("./md5sums", control["md5sums"][0], 0o644, False),
            ("./postinst", b"#!/bin/sh\ntrue\n", 0o755, False),
        ])

    report = verify_deb(_rewrite(package, tmp_path, script))
    assert not report.ok
    assert any("control archive must hold exactly" in p for p in report.problems)


def test_verify_refuses_truncated_checksum_mismatch_and_non_files(built, tmp_path):
    package, checksum, _ = built
    truncated = tmp_path / package.name
    truncated.write_bytes(package.read_bytes()[:100])
    assert not verify_deb(truncated).ok

    wrong = tmp_path / "wrong.sha256"
    wrong.write_text(f"{'0' * 64}  {package.name}\n")
    report = verify_deb(package, wrong)
    assert not report.ok
    assert any("does not match checksum" in p for p in report.problems)

    assert not verify_deb(tmp_path / "missing.deb").ok
    assert not verify_deb(tmp_path).ok  # a directory is not a package
    garbage = tmp_path / "garbage.deb"
    garbage.write_bytes(b"not a package at all")
    report = verify_deb(garbage)
    assert not report.ok
    assert any("bad magic" in p for p in report.problems)


def test_build_refuses_symlinked_package_file(tmp_path):
    source = tmp_path / "source"
    (source / "cypherlibrary").mkdir(parents=True)
    (source / "cypherlibrary" / "cli.py").write_text("def main():\n    return 0\n")
    (source / "LICENSE").write_text("MIT\n")
    (source / "README.md").write_text("# x\n")
    (source / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n')
    outside = tmp_path / "outside.py"
    outside.write_text("evil = True\n")
    (source / "cypherlibrary" / "smuggled.py").symlink_to(outside)
    with pytest.raises(DebError, match="symlinked package file"):
        build_deb(source, tmp_path / "out")


def test_script_build_and_verify_round_trip(tmp_path):
    script = ROOT / "scripts" / "build_deb.py"
    build = subprocess.run(
        [sys.executable, str(script), "build", str(ROOT), str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    assert build.returncode == 0, build.stderr
    assert "unsigned" in build.stdout
    package = tmp_path / f"cypherlibrary_{__version__}_all.deb"
    verify = subprocess.run(
        [sys.executable, str(script), "verify", str(package),
         str(package) + ".sha256"],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    assert verify.returncode == 0, verify.stderr
    assert verify.stdout.startswith("OK:")


def test_acceptance_docs_do_not_gate_v1_on_signing_or_hardware():
    """The zero-cost unsigned .deb + checksum satisfies the v1.0
    installer milestone; signing and physical-device proof are
    post-v1.0 limits, never pending decisions or v1.0 blockers."""
    acceptance = (ROOT / "docs" / "ACCEPTANCE.md").read_text()
    roadmap = (ROOT / "ROADMAP.md").read_text()
    assert "certificate decision pending" not in acceptance
    assert "blockers: signed installer" not in roadmap
    assert "unsigned `.deb`" in acceptance
    assert "not a v1.0 gate" in acceptance
    assert "dpkg -i" in acceptance
