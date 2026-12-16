"""The reader speaks Portuguese first, English one toggle away.

The suite pins English for the long-standing chrome assertions
(tests/conftest.py); these tests clear that pin and assert the
default a Brazilian non-technical reader actually meets: shelf,
add, write, notes, follow, display, help — all in Portuguese, with
book content and metadata shown exactly as written. The toggle on
the display page switches back to English and persists locally.
"""

import json
import re
import urllib.parse
import urllib.request

import pytest

from cypherlibrary.display import DisplaySettings
from cypherlibrary.identity import Identity
from cypherlibrary.node import Node
from cypherlibrary.reader import Reader, serve_reader_in_thread


@pytest.fixture(autouse=True)
def _no_language_pin(monkeypatch):
    monkeypatch.delenv("CYPHERLIBRARY_READER_LANGUAGE", raising=False)


def _text(page: bytes) -> str:
    html = re.sub(r"<style>.*?</style>", "", page.decode(),
                  flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _shelf_with_work():
    node = Node(name="pt")
    record = node.add_work(
        "Era uma vez um livro em português.\n".encode(),
        Identity.generate(), title="Livro de Teste",
        author="Uma Autora", language="pt", license="CC0",
        format=".txt")
    return node, record


def test_default_language_is_portuguese():
    assert DisplaySettings().language == "pt-BR"
    page = Reader(Node(name="empty")).home().decode()
    assert '<html lang="pt-BR">' in page
    for words in ("Sua prateleira", "Adicionar um livro",
                  "Escrever", "Coleções", "Seguindo", "Aparência",
                  "Ajuda", "Suas primeiras obras",
                  "Uma biblioteca que ninguém pode queimar."):
        assert words in page
    for leftover in ("Your shelf", "Add a book", "Continue reading",
                     "Getting your first works"):
        assert leftover not in page


def test_common_path_pages_in_portuguese():
    node, record = _shelf_with_work()
    reader = Reader(node)
    pages = {
        "home": reader.home(),
        "add": reader.add_page(),
        "write": reader.write_page(),
        "following": reader.following_page(),
        "collections": reader.collections_page(),
        "display": reader.display_page(),
        "help": reader.help_page(),
        "work": reader.work_page(record.work_id),
        "read": reader.read_page(record.work_id),
        "search": reader.search("Livro"),
        "curator": reader.curator_page(record.curator),
    }
    expected = {
        "add": "Arquivo do livro",
        "write": "Publicar na minha prateleira",
        "following": "Curadores que você segue",
        "collections": "Listas de leitura assinadas",
        "display": "Idioma da interface",
        "help": "Encontrar e ler",
        "work": "Notas dos leitores",
        "read": "Sobre esta obra",
        "search": "combina(m) no catálogo local",
        "curator": "Obras catalogadas",
    }
    for name, words in expected.items():
        assert words in _text(pages[name]), name
    # Book content and metadata are never translated.
    assert "Era uma vez um livro em português." in _text(pages["read"])
    assert "Livro de Teste" in _text(pages["work"])
    assert "Uma Autora" in _text(pages["work"])
    # No English chrome leftovers on the common path.
    for name, page in pages.items():
        text = _text(page)
        for leftover in ("Add a book", "Your shelf",
                         "Notes from readers", "Write a note",
                         "Curators you follow", "Download verified",
                         "Save progress", "Follow</button>"):
            assert leftover not in text, (name, leftover)


def test_friendly_errors_in_portuguese():
    reader = Reader(Node(name="empty"))
    with pytest.raises(ValueError, match="dê um título"):
        reader.publish_text({"title": "", "text": "oi"})
    with pytest.raises(ValueError, match="arquivo está vazio"):
        reader.add_upload({}, "livro.txt", b"")
    page = reader.add_page(error="esse arquivo está vazio").decode()
    assert "Não deu certo:" in page


def test_note_date_and_counts_format_for_portuguese():
    node, record = _shelf_with_work()
    reader = Reader(node)
    reader.add_note(record.work_id,
                    {"kind": "review", "rating": "5",
                     "text": "Muito bom."})
    text = _text(reader.work_page(record.work_id))
    assert "Resenha" in text
    assert re.search(r"\d{2}/\d{2}/\d{4}", text)
    assert "data declarada, nota assinada" in text
    assert reader._num(1234567) == "1.234.567"


def test_english_toggle_persists_and_reset_keeps_language(tmp_path):
    settings = DisplaySettings(tmp_path)
    assert settings.language == "pt-BR"
    settings.set("default", "serif", "default", "system",
                 "default", "left", "default", language="en")
    assert DisplaySettings(tmp_path).language == "en"
    page = Reader(Node(name="empty"),
                  display=DisplaySettings(tmp_path)).home().decode()
    assert '<html lang="en">' in page
    assert "Your shelf" in page and "Add a book" in page
    # Resetting the display never strands the reader in a language
    # they cannot read their way out of.
    DisplaySettings(tmp_path).reset()
    assert DisplaySettings(tmp_path).language == "en"
    saved = json.loads((tmp_path / "display.json").read_text())
    assert saved["language"] == "en"


def test_legacy_display_file_loads_portuguese(tmp_path):
    (tmp_path / "display.json").write_text(json.dumps(
        {"text_size": "large", "typeface": "sans",
         "line_spacing": "relaxed", "theme": "dark",
         "width": "wide", "alignment": "justified",
         "paragraph_spacing": "relaxed"}), encoding="utf-8")
    settings = DisplaySettings(tmp_path)
    assert settings.language == "pt-BR"
    assert settings.text_size == "large"


def test_display_post_switches_language(tmp_path):
    node = Node(path=str(tmp_path / "shelf"))
    server, base = serve_reader_in_thread(node)
    try:
        with urllib.request.urlopen(base + "/display") as response:
            page = response.read().decode()
        assert "Idioma da interface" in page
        token = re.search(r'name="token" value="([^"]+)"',
                          page).group(1)
        form = urllib.parse.urlencode({
            "token": token, "language": "en",
            "text_size": "default", "typeface": "serif",
            "line_spacing": "default", "theme": "system",
            "width": "default", "alignment": "left",
            "paragraph_spacing": "default"}).encode()
        request = urllib.request.Request(
            base + "/display", data=form, method="POST")
        with urllib.request.urlopen(request) as response:
            page = response.read().decode()
        assert "Interface language" in page
        assert '<html lang="en">' in page
    finally:
        server.shutdown()
        server.server_close()
