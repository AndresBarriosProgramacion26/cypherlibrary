"""EPUB internal links in the reader: footnotes jump, exits don't.

A book's own cross-references — footnote markers, "see chapter 9",
a contents page — used to read as dead text. Now a link that
resolves inside the book to a chapter of the reading order jumps
to that chapter in the reader. A link pointing anywhere else (an
external address, a scheme, an escaping path, a file outside the
reading order) keeps its words and never becomes clickable: a
hostile book must not turn the local reader into a signpost out.
"""

import base64
import io
import zipfile

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubLink, EpubParagraph
from cypherlibrary.reader import Reader

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf"
    media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def make_book(chapters, *, manifest_extra="", files_extra=None):
    manifest = "".join(
        f'<item id="{cid}" href="{href}" media-type="application/xhtml+xml"/>'
        for cid, href, _ in chapters
    ) + manifest_extra
    spine = "".join(f'<itemref idref="{cid}"/>' for cid, _, _ in chapters)
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Livro com Notas</dc:title></metadata>
  <manifest>{manifest}</manifest><spine>{spine}</spine>
</package>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("OEBPS/content.opf", opf)
        for _, href, content in chapters:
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


def links_of(chapter_):
    return [
        segment
        for block in chapter_.blocks if isinstance(block, EpubParagraph)
        for segment in block.segments if isinstance(segment, EpubLink)
    ]


LINKED = make_book([
    ("c1", "text/cap1.xhtml", chapter(
        "Um",
        "<h1>Um</h1>"
        '<p>A afirmação.<a href="#nota1">[1]</a> E segue o texto, '
        'como <a href="../cap2.xhtml#fim">o capítulo dois</a> mostra.</p>'
        '<p id="nota1">1. A nota de rodapé.</p>',
    )),
    ("c2", "cap2.xhtml", chapter(
        "Dois",
        "<h1>Dois</h1>"
        '<p>Volte <a href="text/cap1.xhtml">ao começo</a>.</p>',
    )),
])


def test_internal_links_resolve_to_their_chapter():
    book = extract_epub_text(LINKED)
    first, second = book.chapters
    # Plain text is unchanged by links existing.
    assert first.paragraphs == [
        "A afirmação.[1] E segue o texto, como o capítulo dois mostra.",
        "1. A nota de rodapé.",
    ]
    footnote, cross = links_of(first)
    assert (footnote.text, footnote.chapter) == ("[1]", 0)  # own chapter
    assert (cross.text.strip(), cross.chapter) == ("o capítulo dois", 1)
    (back,) = links_of(second)
    assert back.chapter == 0
    # The raw reference never survives vetting.
    assert all(link.href == "" for link in links_of(first) + links_of(second))
    # Segments reassemble into the paragraph's plain text.
    paragraph = first.blocks[0]
    assert "".join(
        segment.text if isinstance(segment, EpubLink) else segment
        for segment in paragraph.segments
    ) == paragraph


def test_links_pointing_outside_the_book_are_plain_text():
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            "<h1>Um</h1><p>"
            '<a href="https://example.invalid/x">externo</a> '
            '<a href="javascript:alert(1)">script</a> '
            '<a href="data:text/html,oi">dados</a> '
            '<a href="../../fora.xhtml">escapa</a> '
            '<a href="/etc/passwd">absoluto</a> '
            '<a href="ausente.xhtml">ausente</a> '
            '<a href="notas.xhtml">fora da ordem</a> '
            '<a href="cap1.xhtml">si mesmo</a>'
            "</p>",
        ))],
        manifest_extra=(
            '<item id="n" href="notas.xhtml" '
            'media-type="application/xhtml+xml"/>'
        ),
        files_extra={
            "OEBPS/notas.xhtml": chapter("Notas", "<p>Notas.</p>"),
        },
    )
    (chapter_,) = extract_epub_text(data).chapters
    targets = {link.text.strip(): link.chapter
               for link in links_of(chapter_)}
    assert targets == {
        "externo": None,
        "script": None,
        "dados": None,
        "escapa": None,
        "absoluto": None,
        "ausente": None,
        "fora da ordem": None,  # in the archive, not in the reading order
        "si mesmo": 0,
    }


def test_link_wrapping_an_image_keeps_the_image():
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            '<p><a href="cap1.xhtml"><img src="images/mapa.png" '
            'alt="Mapa"/></a></p><p>Depois.</p>',
        ))],
        files_extra={"OEBPS/images/mapa.png": PNG},
    )
    (chapter_,) = extract_epub_text(data).chapters
    assert [image.alt for image in chapter_.images] == ["Mapa"]
    assert links_of(chapter_) == []  # no empty link run around it


def test_html_fallback_chapter_links():
    sloppy = (
        "<html><head><title>Um</title></head><body><h1>Um</h1>"
        '<p>Veja <a href="cap2.xhtml">o dois</a> e '
        '<a href="https://example.invalid/">fora</a>.</p>'
        "</body></html>"
    )
    data = make_book([
        ("c1", "cap1.xhtml", sloppy),
        ("c2", "cap2.xhtml", chapter("Dois", "<h1>Dois</h1><p>Fim.</p>")),
    ])
    first = extract_epub_text(data).chapters[0]
    assert [(link.text.strip(), link.chapter)
            for link in links_of(first)] == [("o dois", 1), ("fora", None)]


def test_reader_renders_contents_anchors_and_only_internal_links():
    data = make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um &lt;script&gt;",
            "<h1>Um &lt;script&gt;</h1>"
            '<p>Nota<a href="cap2.xhtml">[1]</a> e '
            '<a href="https://example.invalid/x">externo</a>.</p>',
        )),
        ("c2", "cap2.xhtml", chapter("Dois", "<h1>Dois</h1><p>A nota.</p>")),
    ])
    node = Node(name="linked-shelf")
    record = node.add_work(data, Identity.generate(),
                           title="Livro com Notas", format="epub",
                           license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    # Contents list and chapter anchors, titles escaped.
    assert "<h2>Contents</h2>" in page
    assert '<a href="#chapter-0">Um &lt;script&gt;</a>' in page
    assert '<a href="#chapter-1">Dois</a>' in page
    assert '<h2 id="chapter-0">' in page
    assert '<h2 id="chapter-1">' in page
    # The footnote jumps; the external link is words only.
    assert '<a href="#chapter-1">[1]</a>' in page
    assert "example.invalid" not in page
    assert "externo" in page
