"""Reader language tags: the read page states the work's language.

``hyphens: auto`` and screen readers only work where the browser
knows the words' language, but the catalog language is free text
from strangers. Only a short well-formed tag every record agrees
on is stated; hostile or free-text claims state nothing.
"""

from cypherlibrary import Identity, Node
from cypherlibrary.reader import Reader, _language_tag

TEXT = "Capítulo um.\nA biblioteca não tem dono.\n".encode("utf-8")


def _shelf(language, title="Biblioteca Livre"):
    node = Node(name="lang-shelf")
    curator = Identity.generate()
    record = node.add_work(
        TEXT, curator, title=title, language=language,
        license="Public domain", format="txt",
    )
    return node, curator, record


def test_read_and_work_pages_state_catalog_language():
    node, _, record = _shelf("pt-BR")
    reader = Reader(node)
    read = reader.read_page(record.work_id).decode()
    assert '<article lang="pt-BR">' in read
    assert '<h1 lang="pt-BR">' in read
    # The reader's own chrome stays English.
    assert '<html lang="en">' in read
    work = reader.work_page(record.work_id).decode()
    assert '<h1 lang="pt-BR">' in work


def test_tag_normalization():
    assert _language_tag("PT-br") == "pt-BR"
    assert _language_tag("zh-hans-cn") == "zh-Hans-CN"
    assert _language_tag(" es ") == "es"
    assert _language_tag("de-CH-1901") == "de-CH-1901"


def test_free_text_and_hostile_language_state_nothing():
    for language in ("Portuguese", 'pt"><script>alert(1)</script>',
                     "pt BR", "p", "pt-", "-pt", "x" * 40, ""):
        assert _language_tag(language) is None, language
    node, _, record = _shelf('pt"><script>alert(1)</script>')
    read = Reader(node).read_page(record.work_id).decode()
    assert "<article>" in read
    assert "<script>" not in read
    assert "lang=\"pt" not in read


def test_disagreeing_records_state_no_language():
    node, curator, record = _shelf("pt")
    other = Identity.generate()
    node.add_work(
        TEXT, other, title="Biblioteca Livre", language="es",
        license="Public domain", format="txt",
    )
    read = Reader(node).read_page(record.work_id).decode()
    assert "<article>" in read
    assert 'lang="pt"' not in read and 'lang="es"' not in read


def test_agreeing_records_state_the_language():
    node, curator, record = _shelf("pt")
    other = Identity.generate()
    node.add_work(
        TEXT, other, title="Biblioteca Livre", language="PT",
        license="Public domain", format="txt",
    )
    read = Reader(node).read_page(record.work_id).decode()
    assert '<article lang="pt">' in read
