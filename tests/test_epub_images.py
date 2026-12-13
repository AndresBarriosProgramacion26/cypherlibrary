"""EPUB images in the reader: raster members only, vetted three ways.

An illustrated book used to open as text alone. Now the reader shows
the raster images each chapter embeds — but the book is untrusted, so
a reference must resolve inside the archive, the manifest must not
contradict the member's type, and the bytes' magic must match before
anything is served. External addresses and disguised members never
reach the page; SVG reaches it only sanitized (test_epub_svg.py).
"""

import base64
import http.client
import io
import zipfile

from cypherlibrary import (
    Identity,
    Node,
    extract_epub_image,
    extract_epub_text,
    serve_reader_in_thread,
)
from cypherlibrary.epub_text import MAX_IMAGE_BYTES, MAX_IMAGES
from cypherlibrary.reader import Reader

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9"
GIF = b"GIF89a" + b"\x01\x00\x01\x00\x00\x00\x00;"
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 8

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
    <dc:title>Livro Ilustrado</dc:title></metadata>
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
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:xlink="http://www.w3.org/1999/xlink">'
        f"<head><title>{title}</title></head><body>{body}</body></html>"
    )


ILLUSTRATED = make_book(
    [
        ("c1", "text/cap1.xhtml", chapter(
            "Um",
            "<h1>Um</h1><p>Antes da figura.</p>"
            '<p><img src="../images/mapa.png" alt="Mapa da ilha"/></p>'
            '<p><img src="../images/foto.jpg" alt=""/></p>',
        )),
        ("c2", "cap2.xhtml", chapter(
            "Dois",
            "<h1>Dois</h1><p>Depois.</p>"
            '<svg><image xlink:href="images/capa.webp"/></svg>'
            '<p><img src="images/selo.gif" alt="Selo"/></p>',
        )),
    ],
    manifest_extra=(
        '<item id="i1" href="images/mapa.png" media-type="image/png"/>'
        '<item id="i2" href="images/foto.jpg" media-type="image/jpeg"/>'
        '<item id="i3" href="images/capa.webp" media-type="image/webp"/>'
        '<item id="i4" href="images/selo.gif" media-type="image/gif"/>'
    ),
    files_extra={
        "OEBPS/images/mapa.png": PNG,
        "OEBPS/images/foto.jpg": JPEG,
        "OEBPS/images/capa.webp": WEBP,
        "OEBPS/images/selo.gif": GIF,
    },
)


def test_images_collected_in_reading_order_and_served_by_index():
    book = extract_epub_text(ILLUSTRATED)
    images = book.images
    assert [(i.index, i.path, i.media_type, i.alt) for i in images] == [
        (0, "OEBPS/images/mapa.png", "image/png", "Mapa da ilha"),
        (1, "OEBPS/images/foto.jpg", "image/jpeg", ""),
        (2, "OEBPS/images/capa.webp", "image/webp", ""),
        (3, "OEBPS/images/selo.gif", "image/gif", "Selo"),
    ]
    # Chapter-relative resolution: cap1 lives in text/, images in ../.
    assert [len(c.images) for c in book.chapters] == [2, 2]
    assert extract_epub_image(ILLUSTRATED, 0) == (PNG, "image/png")
    assert extract_epub_image(ILLUSTRATED, 2) == (WEBP, "image/webp")
    assert extract_epub_image(ILLUSTRATED, 4) is None
    assert extract_epub_image(ILLUSTRATED, -1) is None
    assert extract_epub_image(b"not a book", 0) is None


def test_hostile_references_are_dropped_never_fetched():
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            "<p>Texto.</p>"
            '<img src="https://example.invalid/pixel.png" alt=""/>'
            '<img src="data:image/png;base64,AAAA" alt=""/>'
            '<img src="../../fora.png" alt=""/>'
            '<img src="/etc/passwd.png" alt=""/>'
            '<img src="images/ausente.png" alt=""/>'
            '<img src="images/vetor.svg" alt=""/>'
            '<img src="images/mentira.png" alt=""/>'
            '<img src="images/boa.png" alt="Boa"/>',
        ))],
        manifest_extra=(
            '<item id="v" href="images/vetor.svg" '
            'media-type="image/svg+xml"/>'
            # The manifest contradicts the .png name: refused.
            '<item id="m" href="images/mentira.png" '
            'media-type="image/svg+xml"/>'
            '<item id="b" href="images/boa.png" media-type="image/png"/>'
        ),
        files_extra={
            "OEBPS/images/vetor.svg": "<svg><script>alert(1)</script></svg>",
            "OEBPS/images/mentira.png": PNG,
            "OEBPS/images/boa.png": PNG,
        },
    )
    book = extract_epub_text(data)
    # The SVG reference is vetted like the raster one, but what is
    # served is the sanitized rebuild — the script is gone.
    assert [i.path for i in book.images] == [
        "OEBPS/images/vetor.svg", "OEBPS/images/boa.png"]
    served, media_type = extract_epub_image(data, 0)
    assert media_type == "image/svg+xml"
    assert b"script" not in served and b"alert" not in served
    assert extract_epub_image(data, 1) == (PNG, "image/png")


def test_disguised_and_oversized_members_are_refused():
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            '<img src="images/disfarce.png" alt=""/>'
            '<img src="images/enorme.png" alt=""/>'
            '<img src="images/trocada.jpg" alt=""/>',
        ))],
        files_extra={
            # Named .png, holding HTML: magic bytes refuse it.
            "OEBPS/images/disfarce.png": b"<html><script>alert(1)</script>",
            "OEBPS/images/enorme.png": PNG + b"\x00" * MAX_IMAGE_BYTES,
            # Real PNG bytes under a .jpg name: type disagreement.
            "OEBPS/images/trocada.jpg": PNG,
        },
    )
    assert len(extract_epub_text(data).images) == 3  # refs vetted...
    assert extract_epub_image(data, 0) is None  # ...bytes are not
    assert extract_epub_image(data, 1) is None
    assert extract_epub_image(data, 2) is None


def test_html_fallback_chapter_images_and_book_cap():
    refs = "".join(
        f'<img src="images/mapa.png" alt="n{i}">'
        for i in range(MAX_IMAGES + 5)
    )
    data = make_book(
        [("c1", "cap1.xhtml",
          f"<html><head><title>Um</title></head><body><p>Texto.</p>"
          f"{refs}</body></html>")],
        files_extra={"OEBPS/images/mapa.png": PNG},
    )
    book = extract_epub_text(data)
    assert len(book.images) == MAX_IMAGES
    assert book.truncated


def test_reader_shows_figures_escaped_and_serves_only_vetted_images():
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            "<h1>Um</h1><p>Texto.</p>"
            '<img src="images/mapa.png" '
            'alt="Mapa &quot; onmouseover=&quot;alert(1)"/>',
        ))],
        files_extra={"OEBPS/images/mapa.png": PNG},
    )
    node = Node(name="illustrated-shelf")
    record = node.add_work(data, Identity.generate(),
                           title="Livro Ilustrado", format="epub",
                           license="Public domain")
    reader = Reader(node)
    page = reader.read_page(record.work_id).decode()
    assert f'<img src="/image/{record.work_id}/0"' in page
    assert 'alt="Mapa &quot; onmouseover=&quot;alert(1)"' in page
    assert "<figcaption>Mapa &quot;" in page
    assert "images each chapter embeds" in page
    assert reader.epub_image(record.work_id, 0) == (PNG, "image/png")
    assert reader.epub_image(record.work_id, 1) is None

    # A work not catalogued as EPUB serves no images at all.
    other = node.add_work(b"texto", Identity.generate(), title="Texto",
                          format="txt")
    assert reader.epub_image(other.work_id, 0) is None

    server, base = serve_reader_in_thread(node)
    try:
        conn = http.client.HTTPConnection(base.split("://", 1)[1],
                                          timeout=5)
        conn.request("GET", f"/image/{record.work_id}/0")
        response = conn.getresponse()
        assert response.status == 200
        assert response.getheader("Content-Type") == "image/png"
        assert response.getheader("X-Content-Type-Options") == "nosniff"
        assert response.getheader("Content-Security-Policy") == "sandbox"
        assert response.read() == PNG
        for bad in (f"/image/{record.work_id}/9",
                    f"/image/{record.work_id}/../0",
                    f"/image/{other.work_id}/0"):
            conn.request("GET", bad)
            assert conn.getresponse().status == 404, bad
        conn.request("GET", f"/read/{record.work_id}")
        page_response = conn.getresponse()
        csp = page_response.getheader("Content-Security-Policy")
        assert "img-src 'self'" in csp
        assert "default-src 'none'" in csp
        page_response.read()
    finally:
        server.shutdown()
        server.server_close()


def flow(chapter):
    """The chapter flow as comparable values: text as itself, an
    image as (index, alt)."""
    return [
        block if isinstance(block, str) else (block.index, block.alt)
        for block in chapter.blocks
    ]


def test_images_sit_in_the_chapter_flow_where_placed():
    data = make_book(
        [
            ("c1", "cap1.xhtml", chapter(
                "Um",
                "<h1>Um</h1><p>Antes da figura.</p>"
                '<figure><img src="images/mapa.png" alt="Mapa"/>'
                "<figcaption>Legenda do mapa.</figcaption></figure>"
                '<p>Meio <img src="images/foto.jpg" alt="Foto"/> '
                "depois da foto.</p>"
                '<div><svg><image xlink:href="images/capa.webp"/>'
                "</svg></div>"
                "<p>Fim.</p>",
            )),
            ("c2", "cap2.xhtml", chapter(
                "Dois",
                # The heading becomes the title and leaves the flow;
                # the image placed inside it stays, at the start.
                '<h1>Dois <img src="images/selo.gif" alt="Selo"/></h1>'
                "<p>Texto do capítulo.</p>",
            )),
        ],
        files_extra={
            "OEBPS/images/mapa.png": PNG,
            "OEBPS/images/foto.jpg": JPEG,
            "OEBPS/images/capa.webp": WEBP,
            "OEBPS/images/selo.gif": GIF,
        },
    )
    book = extract_epub_text(data)
    first, second = book.chapters
    assert flow(first) == [
        "Antes da figura.",
        # The captioned figure is one group: its plain text
        # is the caption, its image inside it (index 0).
        "Legenda do mapa.",
        "Meio",  # an image inside a paragraph splits it there
        (1, "Foto"),
        "depois da foto.",
        (2, ""),  # div + SVG cover shape keeps its place
        "Fim.",
    ]
    assert first.paragraphs == [
        "Antes da figura.", "Legenda do mapa.", "Meio",
        "depois da foto.", "Fim.",
    ]
    assert flow(second) == [(3, "Selo"), "Texto do capítulo."]
    assert second.paragraphs == ["Texto do capítulo."]
    # The flow images are the chapter images: same objects,
    # indexes — including the one inside the captioned
    # figure group.
    from cypherlibrary.epub_text import _block_images

    for chapter_ in book.chapters:
        in_flow = _block_images(chapter_.blocks)
        assert len(in_flow) == len(chapter_.images)
        assert all(a is b for a, b in zip(in_flow, chapter_.images))


def test_html_fallback_chapter_keeps_image_order():
    sloppy = (
        "<html><head><title>Um</title></head><body><h1>Um</h1>"
        '<p>Antes <img src="images/mapa.png" alt="Mapa"> depois'
        "<p>Meio"
        '<div><img src="images/foto.jpg" alt="Foto"></div>'
        "<p>Fim.</body></html>"
    )
    data = make_book(
        [("c1", "cap1.xhtml", sloppy)],
        files_extra={
            "OEBPS/images/mapa.png": PNG,
            "OEBPS/images/foto.jpg": JPEG,
        },
    )
    chapter_ = extract_epub_text(data).chapters[0]
    # The repeated title heading leaves the flow; order is kept.
    assert flow(chapter_) == [
        "Antes", (0, "Mapa"), "depois", "Meio", (1, "Foto"), "Fim.",
    ]
    assert chapter_.paragraphs == ["Antes", "depois", "Meio", "Fim."]


def test_hostile_image_vanishes_from_flow_text_order_intact():
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            "<p>Antes "
            '<img src="https://example.invalid/pixel.png" alt=""/>'
            " meio "
            '<img src="images/ausente.png" alt=""/>'
            " ainda "
            '<img src="images/boa.png" alt="Boa"/>'
            " depois.</p>",
        ))],
        files_extra={"OEBPS/images/boa.png": PNG},
    )
    chapter_ = extract_epub_text(data).chapters[0]
    assert flow(chapter_) == [
        "Antes", "meio", "ainda", (0, "Boa"), "depois.",
    ]
    assert [i.path for i in chapter_.images] == ["OEBPS/images/boa.png"]


def test_text_cap_cuts_the_flow_and_images_after_it(monkeypatch):
    import cypherlibrary.epub_text as epub_text

    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            "<p>12345</p>"
            '<img src="images/mapa.png" alt="Mapa"/>'
            "<p>67890</p>"
            '<img src="images/foto.jpg" alt="Foto"/>'
            "<p>extra</p>",
        ))],
        files_extra={
            "OEBPS/images/mapa.png": PNG,
            "OEBPS/images/foto.jpg": JPEG,
        },
    )
    # The cap lands inside the second paragraph: the image placed
    # after that text is cut with it, from flow and image list.
    monkeypatch.setattr(epub_text, "MAX_TEXT_CHARS", 8)
    book = extract_epub_text(data)
    assert book.truncated
    assert flow(book.chapters[0]) == ["12345", (0, "Mapa"), "678"]
    assert [i.index for i in book.images] == [0]
    # The cap exactly full before an image: the image sits inside
    # the part that reads and is kept; the text after it is cut.
    monkeypatch.setattr(epub_text, "MAX_TEXT_CHARS", 5)
    book = extract_epub_text(data)
    assert book.truncated
    assert flow(book.chapters[0]) == ["12345", (0, "Mapa")]


def test_image_cap_drops_later_images_from_flow_keeps_text(monkeypatch):
    import cypherlibrary.epub_text as epub_text

    monkeypatch.setattr(epub_text, "MAX_IMAGES", 1)
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            "<p>Antes.</p>"
            '<img src="images/mapa.png" alt="Mapa"/>'
            "<p>Meio.</p>"
            '<img src="images/foto.jpg" alt="Foto"/>'
            "<p>Fim.</p>",
        ))],
        files_extra={
            "OEBPS/images/mapa.png": PNG,
            "OEBPS/images/foto.jpg": JPEG,
        },
    )
    book = extract_epub_text(data)
    assert book.truncated
    assert flow(book.chapters[0]) == [
        "Antes.", (0, "Mapa"), "Meio.", "Fim.",
    ]
    assert book.chapters[0].paragraphs == ["Antes.", "Meio.", "Fim."]


def test_reader_shows_figure_between_paragraphs(tmp_path):
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um",
            "<h1>Um</h1><p>Antes da figura.</p>"
            '<p><img src="images/mapa.png" alt="Mapa"/></p>'
            "<p>Depois da figura.</p>",
        ))],
        files_extra={"OEBPS/images/mapa.png": PNG},
    )
    node = Node(name="inline-shelf", path=tmp_path)
    record = node.add_work(data, Identity.generate(),
                           title="Livro Ilustrado", format="epub",
                           license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert page.index("Antes da figura.") < page.index("<figure>") \
        < page.index("Depois da figura.")
    assert 'loading="lazy"' in page
    assert "shown where the chapter places them" in page
    assert "shown at its end" not in page
