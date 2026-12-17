"""Windows installer: wizard shape, shortcuts, shelf preservation.

The .exe cannot run on this Linux VM; these tests pin the NSIS
script and builder contract so the installer's promises (per-user,
no admin, desktop icon, Portuguese wizard, uninstaller preserves
the shelf) cannot regress silently. The owner's install on real
Windows is the end-to-end proof.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NSI = (ROOT / "packaging/windows/cypherlibrary.nsi").read_text(
    encoding="utf-8")


def test_wizard_is_portuguese_step_by_step():
    assert 'MUI_LANGUAGE "PortugueseBR"' in NSI
    for page in ("MUI_PAGE_WELCOME", "MUI_PAGE_LICENSE",
                 "MUI_PAGE_DIRECTORY", "MUI_PAGE_INSTFILES",
                 "MUI_PAGE_FINISH"):
        assert page in NSI
    assert "passo a passo" in NSI
    assert "Abrir o LIV agora" in NSI


def test_per_user_no_admin_desktop_and_start_menu_icons():
    assert "RequestExecutionLevel user" in NSI
    assert r'InstallDir "$LOCALAPPDATA\Programs\CypherLibrary"' in NSI
    assert r'CreateShortcut "$DESKTOP\LIV — Biblioteca.lnk"' in NSI
    assert r"$SMPROGRAMS\CypherLibrary (LIV)" in NSI
    assert "liv.ico" in NSI


def test_uninstaller_preserves_the_shelf():
    assert "WriteUninstaller" in NSI
    assert "CurrentVersion\\Uninstall\\CypherLibrary" in NSI
    # The uninstall section removes only the install dir; the shelf
    # lives in %LOCALAPPDATA%\CypherLibrary and is never removed.
    uninstall = NSI.split('Section "Uninstall"')[1]
    assert 'RMDir /r "$INSTDIR"' in uninstall
    assert r"$LOCALAPPDATA\CypherLibrary" not in uninstall
    assert "NÃO será apagada" in NSI


def test_icon_is_multi_size_ico():
    icon = ROOT / "packaging/windows/liv.ico"
    data = icon.read_bytes()
    assert data[:4] == b"\x00\x00\x01\x00"  # ICO magic
    count = int.from_bytes(data[4:6], "little")
    assert count >= 6


def test_builder_fails_clearly_without_makensis(monkeypatch, tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "build_windows_installer",
        ROOT / "scripts/build_windows_installer.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.shutil, "which", lambda _: None)
    try:
        module.build_installer(ROOT, tmp_path)
    except Exception as exc:
        assert "makensis" in str(exc)
    else:
        raise AssertionError("builder must refuse without NSIS")


def test_shortcuts_are_windowless_no_black_terminal():
    # The first real Windows user got a black empty terminal from
    # a .cmd shortcut. Shortcuts and the finish-page run must use
    # pythonw + liv_launcher.pyw; the .cmd is diagnostic only and
    # no shortcut may target it.
    assert NSI.count(r'"$INSTDIR\python\pythonw.exe"') >= 3
    assert NSI.count("liv_launcher.pyw") >= 3
    assert 'MUI_FINISHPAGE_RUN_FUNCTION "AbrirLivAgora"' in NSI
    for line in NSI.splitlines():
        if "CreateShortcut" in line or "Exec" in line:
            assert "CypherLibrary.cmd" not in line
