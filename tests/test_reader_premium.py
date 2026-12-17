"""Premium reader experience: emerald and brass, clear organisation.

The owner judged the installed reader's design, colours, and
organisation from real screenshots and ordered a premium
redesign: the emerald-and-brass palette he chose in every theme
(no brown ground), a shelf of book cards with obvious read /
download actions, search filters labelled in plain Portuguese
with examples, and a welcoming empty shelf with one clear
button and no terminal command anywhere on the common path.
"""

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.reader import Reader, _STYLE


@pytest.fixture(autouse=True)
def _portuguese_first(monkeypatch):
    # The suite pins English; these assertions are about the
    # Portuguese a Brazilian reader actually meets.
    monkeypatch.delenv("CYPHERLIBRARY_READER_LANGUAGE",
                       raising=False)


def _reader_with_work():
    node = Node(name="premium-shelf")
    record = node.add_work(
        "Capítulo um.\n\nComeça devagar.\n".encode("utf-8"),
        Identity.generate(), title="Dom Casmurro",
        author="Machado de Assis", language="pt",
        license="Public domain", format="txt")
    return Reader(node), record


def test_palette_is_emerald_and_brass_in_every_theme():
    for variable in ("--link:#0d5c46", "--gold:#b08a2e",
                     "--mast:#0b3d2e", "--paper:#081a12",
                     "--gold:#c9a959"):
        assert variable in _STYLE, variable
    for old_brown in ("#14100b", "#7a5410", "#8a6410", "#241c11",
                      "#1e180e", "#5c4a26"):
        assert old_brown not in _STYLE, old_brown


def test_empty_shelf_one_clear_button_no_terminal():
    page = Reader(Node(name="empty")).home().decode()
    assert "Colocar as obras iniciais na prateleira" in page
    assert 'class="primary"' in page
    assert "empty-shelf" in page
    # No terminal command on the common path.
    for command in ("cypherlibrary --data", "commons seed",
                    "python3 cypherlibrary.pyz", "add-many"):
        assert command not in page, command


def test_search_filters_are_labelled_in_plain_portuguese():
    page = Reader(Node(name="empty")).home().decode()
    for label in ("Idioma", "Formato", "Etiqueta", "Autor",
                  "Ano de", "Ano até", "ex.: pt", "ex.: epub, pdf",
                  "dentro dos livros guardados aqui",
                  "só obras guardadas aqui"):
        assert label in page, label
    assert 'class="filters"' in page
    assert 'class="search-row"' in page


def test_shelf_cards_have_cover_and_obvious_action():
    reader, record = _reader_with_work()
    page = reader.home().decode()
    assert "work-card" in page
    assert 'class="cover cover-' in page
    assert "Dom Casmurro" in page
    assert "Machado de Assis" in page
    assert "Ler aqui" in page
    assert f'href="/read/{record.work_id}"' in page
    # Network state is a visible panel, off by default.
    assert "net-strip" in page
    assert "Rede desligada" in page


def test_network_page_explains_before_the_switch_in_portuguese():
    page = Reader(Node(name="empty")).network_page().decode()
    assert page.index("endereço IP fica visível") < \
        page.index("Conectar à rede")
    assert "desligado até você ligar" in page
