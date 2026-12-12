"""In-place EPUB reading: spine text extraction, hostile books, reader.

The book is untrusted input from a stranger's shelf. The safety
property mirrors the reader's: chapter markup is parsed only to
recover its words, which are then escaped — a chapter full of script,
images, and external links displays as inert text, and one bad
chapter never takes the rest of the book (or the reader) down.
"""

import io
import zipfile

import pytest

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubTextError
from cypherlibrary.reader import Reader

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf"
    media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def make_book(chapters, *, spine_extra="", manifest_extra="", files_extra=None):
    """chapters: list of (id, href, xhtml-or-None). href is as written
    in the manifest; the file is stored under OEBPS/<href> unless its
    content is None (missing on purpose)."""
    manifest = "".join(
        f'<item id="{cid}" href="{href}" media-type="application/xhtml+xml"/>'
        for cid, href, _ in chapters
    ) + manifest_extra
    spine = "".join(
        f'<itemref idref="{cid}"/>' for cid, _, _ in chapters
    ) + spine_extra
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Livro de Teste</dc:title></metadata>
  <manifest>{manifest}</manifest><spine>{spine}</spine>
</package>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("OEBPS/content.opf", opf)
        for _, href, content in chapters:
            if content is not None:
                archive.writestr("OEBPS/" + href.split("#")[0], content)
        for name, content in (files_extra or {}).items():
            archive.writestr(name, content)
    return buffer.getvalue()


def chapter(title, body):
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml">'
        f"<head><title>{title}</title></head><body>{body}</body></html>"
    )


BOOK = make_book([
    ("c2", "cap2.xhtml", chapter("Capítulo Dois",
     "<h1>Capítulo Dois</h1><p>Segundo &amp; último.</p>")),
    ("c1", "cap1.xhtml", chapter("Capítulo Um",
     "<h1>Capítulo Um</h1><p>A biblioteca <em>não</em> tem dono.</p>"
     "<p>Veja <a href=\"https://example.invalid/x\">este link</a>.</p>"
     "<script>alert(1)</script><style>p{color:red}</style>")),
])


def test_spine_order_titles_and_text_only():
    # Manifest order is c2, c1; the spine (same order here) decides.
    book = extract_epub_text(BOOK)
    assert [c.title for c in book.chapters] == ["Capítulo Dois", "Capítulo Um"]
    first, second = book.chapters
    assert first.paragraphs == ["Segundo & último."]
    assert second.paragraphs == [
        "A biblioteca não tem dono.",
        "Veja este link.",  # link text kept, address dropped
    ]
    assert book.skipped == 0 and not book.truncated
    whole = " ".join(p for c in book.chapters for p in c.paragraphs)
    assert "alert" not in whole and "color" not in whole  # script/style gone
    assert "example.invalid" not in whole


def test_linear_no_and_non_reading_items_skipped():
    data = make_book(
        [("c1", "cap1.xhtml", chapter("Um", "<p>Texto.</p>"))],
        spine_extra='<itemref idref="nav" linear="no"/>'
                    '<itemref idref="ncx"/>',
        manifest_extra='<item id="nav" href="nav.xhtml" '
                       'media-type="application/xhtml+xml"/>'
                       '<item id="ncx" href="toc.ncx" '
                       'media-type="application/x-dtbncx+xml"/>',
        files_extra={"OEBPS/nav.xhtml": chapter("Nav", "<p>Índice</p>"),
                     "OEBPS/toc.ncx": "<ncx/>"},
    )
    book = extract_epub_text(data)
    assert [c.title for c in book.chapters] == ["Um"]


def test_plain_doctype_and_named_entities_read_entity_declarations_refused():
    ok = (
        '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
        '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">'
        '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
        "<h1>Um</h1><p>Espaço&nbsp;fino &mdash; travessão.</p>"
        "</body></html>"
    )
    hostile = (
        '<!DOCTYPE html [<!ENTITY boom "boom">]>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
        "<p>&boom;&boom;&boom;</p></body></html>"
    )
    data = make_book([("bad", "bad.xhtml", hostile),
                      ("ok", "ok.xhtml", ok)])
    book = extract_epub_text(data)
    assert book.chapters[0].paragraphs == []
    assert "entities" in book.chapters[0].note
    # The rest of the book still reads; &nbsp;/&mdash; became characters.
    assert book.chapters[1].paragraphs == ["Espaço fino — travessão."]


def test_escaping_missing_and_unknown_spine_entries_skipped_not_fetched():
    data = make_book(
        [("esc", "../../outside.xhtml", None),
         ("web", "https://example.invalid/cap.xhtml", None),
         ("gone", "gone.xhtml", None),
         ("ok", "ok.xhtml", chapter("Ok", "<p>Presente.</p>"))],
        spine_extra='<itemref idref="ghost"/>',
        files_extra={"outside.xhtml": chapter("Fora", "<p>Segredo.</p>")},
    )
    book = extract_epub_text(data)
    notes = [c.note for c in book.chapters]
    assert sum(1 for note in notes if note) == 4
    assert book.chapters[3].paragraphs == ["Presente."]
    whole = " ".join(p for c in book.chapters for p in c.paragraphs)
    assert "Segredo" not in whole  # escaping the archive: never read


def test_oversized_chapter_and_text_cap(monkeypatch):
    import cypherlibrary.epub_text as epub_text

    monkeypatch.setattr(epub_text, "MAX_CHAPTER_BYTES", 200)
    data = make_book([
        ("big", "big.xhtml", chapter("Grande", "<p>" + "x" * 500 + "</p>")),
        ("ok", "ok.xhtml", chapter("Ok", "<p>Curto.</p>")),
    ])
    book = extract_epub_text(data)
    assert "larger" in book.chapters[0].note
    assert book.chapters[1].paragraphs == ["Curto."]

    monkeypatch.setattr(epub_text, "MAX_CHAPTER_BYTES", 2 * 1024 * 1024)
    monkeypatch.setattr(epub_text, "MAX_TEXT_CHARS", 10)
    book = extract_epub_text(BOOK)
    assert book.truncated
    total = sum(len(p) for c in book.chapters for p in c.paragraphs)
    assert total <= 10


def test_malformed_html_chapter_falls_back_to_text():
    sloppy = ("<html><head><title>Solto</title></head><body>"
              "<h1>Solto</h1><p>Primeiro parágrafo<p>Segundo<br>terceiro"
              "<script>alert(2)</script></body></html>")
    data = make_book([("c1", "cap1.html", sloppy)])
    # Manifest still claims xhtml; the bytes decide the fallback.
    book = extract_epub_text(data)
    assert book.chapters[0].title == "Solto"
    assert "Primeiro parágrafo" in book.chapters[0].paragraphs
    assert "alert" not in " ".join(book.chapters[0].paragraphs)


def test_not_an_epub_and_empty_spine_refused():
    with pytest.raises(EpubTextError):
        extract_epub_text(b"<html><script>alert(1)</script></html>")
    with pytest.raises(EpubTextError):
        extract_epub_text(make_book([]))


def test_reader_opens_epub_in_place_escaped():
    hostile_text = chapter(
        "Capítulo &lt;script&gt;",
        "<h1>Capítulo &lt;script&gt;</h1>"
        "<p>Texto &lt;img src=x onerror=alert(1)&gt; inerte.</p>"
        '<p><img src="https://example.invalid/pixel.png" alt=""/></p>',
    )
    data = make_book([("c1", "cap1.xhtml", hostile_text)])
    node = Node(name="epub-shelf")
    record = node.add_work(data, Identity.generate(), title="Livro de Teste",
                           author="Autora Exemplo", format="epub",
                           license="Public domain")
    reader = Reader(node)
    assert "Read here" in reader.work_page(record.work_id).decode()
    page = reader.read_page(record.work_id).decode()
    assert "Texto &lt;img src=x onerror=alert(1)&gt; inerte." in page
    assert "<script>" not in page and "<img" not in page
    assert "example.invalid" not in page  # no external resource is loaded
    assert "plain text extracted from the EPUB" in page
    assert "Download verified copy" in page
    assert "Your reading" in page  # progress form rides along


def test_reader_epub_claim_with_html_bytes_is_honest_not_rendered():
    node = Node()
    record = node.add_work(b"<html><script>alert(1)</script></html>",
                           Identity.generate(), title="Disfarçado",
                           format="epub")
    page = Reader(node).read_page(record.work_id).decode()
    assert "could not be opened as one here" in page
    assert "<script>alert" not in page
    assert "Download verified copy" in page


def test_reader_catalog_only_epub_still_not_fetched():
    origin = Node(name="origin")
    record = origin.add_work(BOOK, Identity.generate(), title="Livro de Teste",
                             format="epub")
    shelf = Node(name="shelf", accept_work=lambda r: False)
    shelf.sync_from(origin)
    assert not shelf.has_work(record.work_id)
    assert Reader(shelf).read_page(record.work_id) is None
