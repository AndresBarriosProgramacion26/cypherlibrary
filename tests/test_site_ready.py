"""The site in ``site/``: built and checked before v1.0 closed,
published at v1.0 after final acceptance. These tests
keep it honest and in step with the curated classics it shows —
the slogan exact, the shelf counts matching the real list, no
external requests, no invented claims, no personal data, and no
company names."""

import json
import re
from pathlib import Path

from cypherlibrary.classics import CLASSICS

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
SLOGAN = "Livros livres, guardados por todos."


def _site_text():
    return {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(SITE.iterdir())
        if path.is_file() and path.name != ".nojekyll"
    }


def test_site_files_exist_and_stay_light():
    for name in ("index.html", "classics.json", "README.md",
                 "README.pt-BR.md", ".nojekyll"):
        assert (SITE / name).is_file(), name
    total = sum(path.stat().st_size for path in SITE.iterdir()
                if path.is_file())
    # One page a cheap phone can load whole: no build step, no
    # assets, nothing to fetch after the first byte.
    assert total < 100_000


def test_slogan_and_nickname_are_exact():
    html = _site_text()["index.html"]
    assert SLOGAN in html
    assert "<title>CypherLibrary (LIV)" in html
    # The nickname is explained, briefly and without hype.
    assert "três letras, uma sílaba" in html
    assert "livro" in html and "live" in html


def test_no_external_urls_or_requests():
    for name, text in _site_text().items():
        assert "http://" not in text, name
        assert "https://" not in text, name
        assert "@import" not in text, name
        assert "url(" not in text, name
        # One inline script is allowed (the Guardar um livro
        # helper); it must never load anything external.
        assert "<script src" not in text.lower(), name
        assert not re.search(r'(?:src|href)\s*=\s*["\']//', text), name


def test_classics_shelf_matches_the_real_list():
    fetch = json.loads(
        (ROOT / "classics-fetch-list.json").read_text(
            encoding="utf-8"))
    site_data = json.loads(_site_text()["classics.json"])
    html = _site_text()["index.html"]

    assert len(CLASSICS) == 13
    assert sum(entry.volumes for entry in CLASSICS) == 17
    assert len(fetch["works"]) == 17
    assert site_data["classics"] == len(CLASSICS)
    assert len(site_data["works"]) == len(fetch["works"])
    # Same works, same order, same pinned bytes — a mirror, not a
    # second curation that could drift or invent a book.
    for mirrored, source in zip(site_data["works"],
                                fetch["works"]):
        for field in ("title", "author", "year", "language",
                      "format", "size", "sha256"):
            assert mirrored[field] == source[field]
    assert f'data-classics="{len(CLASSICS)}"' in html
    assert f'data-works="{len(fetch["works"])}"' in html
    for entry in CLASSICS:
        assert entry.title in html
        assert entry.author in html


def test_honest_limits_and_no_fake_browser_node():
    html = _site_text()["index.html"]
    # Uncensorable is not absolute, said on the page itself.
    assert "Se nenhum nó guardar uma obra, ela desaparece" in html
    # The WebRTC light node is planned, not claimed working.
    assert "WebRTC" in html
    assert "ainda não existe" in html
    assert "não conecta com nenhum par" in html
    # No invented adoption: no user/node counts are claimed.
    assert not re.search(r"\d[\d.,]*\s*(usuários|users|nós ativos|"
                         r"active nodes)", html)


def test_no_personal_data_or_company_names():
    companies = (
        "google", "amazon", "microsoft", "apple", "meta platforms",
        "facebook", "instagram", "twitter", "netflix", "spotify",
        "gutenberg", "wikimedia", "wikipedia",
    )
    for name, text in _site_text().items():
        lowered = text.lower()
        assert "\u00e1lesson" not in lowered, name
        assert "ales" + "son" not in lowered, name
        assert not re.search(
            r"[\w.+-]+@[\w-]+\.[\w.]+", text), name
        assert not re.search(
            r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", text), name
        for company in companies:
            assert company not in lowered, (name, company)


def test_publish_steps_name_the_gh_pages_route():
    # Published at v1.0 after final acceptance; branch deploys only
    # accept the root or /docs, so the orphan gh-pages branch carries
    # this folder's contents at its root.
    for name in ("README.md", "README.pt-BR.md"):
        text = _site_text()[name]
        assert SLOGAN in text
        assert "gh-pages" in text
    assert "not published yet" not in _site_text()["README.md"]
    assert "ainda não publicado" not in _site_text()["README.pt-BR.md"]


def test_every_card_downloads_the_pinned_book():
    # A shelf a visitor cannot take a book from is a poster, not a
    # library: every work is hosted under books/, byte-identical to
    # its pin, and linked from the page.
    import hashlib

    site_data = json.loads(_site_text()["classics.json"])
    html = _site_text()["index.html"]
    for work in site_data["works"]:
        path = SITE / work["file"]
        assert path.is_file(), work["file"]
        raw = path.read_bytes()
        assert len(raw) == work["size"], work["file"]
        assert hashlib.sha256(raw).hexdigest() == work["sha256"]
        assert f'href="{work["file"]}"' in html, work["file"]


def test_every_card_has_ler_and_baixar_buttons():
    # The owner clicked the shelf and nothing opened for him: every
    # work needs a Ler page that renders in any browser and a Baixar
    # link to the pinned file.
    site_data = json.loads(_site_text()["classics.json"])
    html = _site_text()["index.html"]
    for work in site_data["works"]:
        assert f'href="{work["read"]}">Ler</a>' in html, work["title"]
        assert f'href="{work["file"]}" download>Baixar' in html
        if work["format"] == "epub":
            page = SITE / work["read"]
            assert page.is_file(), work["read"]
            text = page.read_text(encoding="utf-8")
            import html as _html
            assert work["title"] in _html.unescape(text)
            assert "<script" not in text.lower()
            assert len(text) > 50_000, work["read"]


def test_guardar_um_livro_button_and_helper():
    # The owner looked for the upload button and found none: the
    # header carries it, and the section explains the honest model
    # (no central server; the book enters through your own shelf)
    # while preparing the work locally in the browser.
    html = _site_text()["index.html"]
    assert 'href="#guardar">Guardar um livro</a>' in html
    assert 'id="guardar"' in html
    assert 'id="arquivo"' in html
    assert "crypto.subtle.digest" in html
    assert "Não há um servidor central" in html


def test_download_button_and_how_it_works():
    # The owner: site visitors need a button to download the
    # software and the explanation of how the network works,
    # inside the site. The download is the single-file app built
    # from this tree, pinned by the sha256 the page prints.
    import hashlib
    html = _site_text()["index.html"]
    assert 'href="#baixar">Baixar o LIV</a>' in html
    assert "Baixar o LIV, sua biblioteca descentralizada e colaborativa" in html
    assert 'href="#como-funciona">Como funciona</a>' in html
    assert "o seu computador é a biblioteca" in html
    assert "Não existe um servidor" in html
    for name in ("cypherlibrary.pyz",
                 "CypherLibrary-0.1.0-windows.zip",
                 "CypherLibrary-Setup-0.1.0.exe"):
        artifact = SITE / "download" / name
        assert artifact.is_file(), name
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        assert digest in html, f"page must print {name}'s sha256"
    assert "Baixar o LIV para Windows" in html
    # The Windows package bundles its interpreter: the page must
    # not tell Windows users to install Python first (the first
    # real Windows user hit exactly that wall).
    # The Windows download is a step-by-step installer with a
    # desktop icon (the owner's express request after the zip
    # failed him twice); no Python prerequisite, honestly unsigned.
    assert "instalador, passo a passo" in html
    assert "ícone do LIV na sua área de trabalho" in html
    assert "10 MB" in html
    assert "assinatura digital" in html


def test_site_mentions_writing_and_commenting():
    # The showcase must not undersell the app: signed notes,
    # following curators and writing/publishing shipped in the
    # reader, so the site says they exist.
    html = _site_text()["index.html"]
    assert "Não é só guardar: é conversar e escrever" in html
    assert "Comentar e resenhar" in html
    assert "Seguir curadores" in html
    assert "Escrever e publicar" in html
