"""EPUB SVG images: shown only as a sanitized rebuild.

SVG covers and diagrams are common in real EPUBs and used to vanish
from the reader. Raw SVG is a document, though — script, event
handlers, foreign HTML, animation, external references — so the
reader rebuilds the picture from an allowlist of drawing elements
and attributes and never serves the book's own bytes.
"""

import http.client

from cypherlibrary import (
    Identity,
    Node,
    extract_epub_image,
    extract_epub_text,
    serve_reader_in_thread,
)
from cypherlibrary.epub_text import MAX_SVG_BYTES, _sanitize_svg
from test_epub_images import chapter, make_book

COVER = (
    '<svg xmlns="http://www.w3.org/2000/svg" '
    'xmlns:xlink="http://www.w3.org/1999/xlink" '
    'viewBox="0 0 100 140" onload="alert(1)">'
    "<title>Capa</title>"
    "<script>alert(2)</script>"
    "<style>.titulo { fill: #123456; font-size: 12px }</style>"
    "<defs><linearGradient id=\"fundo\">"
    '<stop offset="0" stop-color="navy"/>'
    '<stop offset="1" stop-color="teal"/></linearGradient></defs>'
    '<rect width="100" height="140" fill="url(#fundo)"/>'
    '<circle cx="50" cy="50" r="20" fill="gold" '
    'onclick="alert(3)"/>'
    '<text class="titulo" x="50" y="100" '
    'text-anchor="middle">A Ilha</text>'
    "</svg>"
)


def book_with_svg(svg, *, manifest_media="image/svg+xml"):
    return make_book(
        [("c1", "cap1.xhtml", chapter(
            "Um", '<p>Texto.</p><img src="images/capa.svg" '
            'alt="Capa do livro"/>'))],
        manifest_extra=(
            f'<item id="capa" href="images/capa.svg" '
            f'media-type="{manifest_media}"/>'),
        files_extra={"OEBPS/images/capa.svg": svg},
    )


def test_svg_cover_is_listed_and_served_sanitized():
    data = book_with_svg(COVER)
    book = extract_epub_text(data)
    assert [(i.path, i.media_type, i.alt) for i in book.images] == [
        ("OEBPS/images/capa.svg", "image/svg+xml", "Capa do livro")]
    served, media_type = extract_epub_image(data, 0)
    assert media_type == "image/svg+xml"
    text = served.decode("utf-8")
    # The drawing survives: gradient, shapes, class style, words.
    assert 'viewBox="0 0 100 140"' in text
    assert "linearGradient" in text and "url(#fundo)" in text
    assert ".titulo" in text and "A Ilha" in text
    # Nothing executable or external does.
    assert "script" not in text and "alert" not in text
    assert "onload" not in text and "onclick" not in text


def test_hostile_svg_constructs_are_stripped():
    hostile = (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" '
        'viewBox="0 0 10 10">'
        '<style>@import url(https://example.invalid/x.css);</style>'
        "<style>.ok { fill: red }</style>"
        '<foreignObject><body xmlns="http://www.w3.org/1999/xhtml">'
        "<p>html</p></body></foreignObject>"
        '<image href="https://example.invalid/pixel.png"/>'
        '<a href="https://example.invalid/"><circle r="4"/></a>'
        '<use xlink:href="https://example.invalid/x.svg#y"/>'
        '<use href="#local"/>'
        '<rect id="local" width="5" height="5" '
        'style="fill: green; stroke: url(https://example.invalid)"/>'
        '<animate attributeName="x" values="0;9"/>'
        '<set attributeName="fill" to="red"/>'
        '<path d="M0 0L9 9" fill="url(https://example.invalid)"/>'
        "</svg>"
    )
    served = _sanitize_svg(hostile.encode()).decode("utf-8")
    assert "example.invalid" not in served
    assert "foreignObject" not in served and "html" not in served
    assert "animate" not in served and "<set" not in served
    assert "@import" not in served and ".ok" in served
    # The link is unwrapped, its drawing kept; the local use and
    # the inert half of the style attribute survive.
    assert '<circle r="4"' in served
    assert 'href="#local"' in served
    assert "fill: green" in served and "stroke" not in served
    assert 'd="M0 0L9 9"' in served  # path kept, external fill gone


def test_non_svg_and_unbounded_members_are_refused():
    assert _sanitize_svg(b"<html><body>x</body></html>") is None
    assert _sanitize_svg(b"not xml at all") is None
    assert _sanitize_svg(b"") is None
    # Entity declarations refuse the document, as in chapters.
    assert _sanitize_svg(
        b'<!DOCTYPE svg [<!ENTITY x "y">]><svg>&x;</svg>') is None
    assert _sanitize_svg(
        b"<svg>" + b"<g/>" * 20_000 + b"</svg>") is None
    assert _sanitize_svg(
        b"<svg>" + b" " * MAX_SVG_BYTES + b"</svg>") is None
    deep = b"<svg>" + b"<g>" * 100 + b"</g>" * 100 + b"</svg>"
    assert _sanitize_svg(deep) is None


def test_manifest_contradiction_and_disguise_are_refused():
    # Manifest calls the .svg member a PNG: reference dropped.
    data = book_with_svg(COVER, manifest_media="image/png")
    assert extract_epub_text(data).images == []
    # Named .svg, holding HTML: listed by reference, refused by
    # content — never relabelled or served raw.
    data = book_with_svg("<html><script>alert(1)</script></html>")
    assert len(extract_epub_text(data).images) == 1
    assert extract_epub_image(data, 0) is None


def test_reader_serves_sanitized_svg_with_sandbox(tmp_path):
    node = Node(name="leitora", path=tmp_path / "shelf")
    record = node.add_work(
        book_with_svg(COVER), Identity.generate(), title="A Ilha",
        author="Autora", format="epub", language="pt",
        license="Public domain")
    server, base = serve_reader_in_thread(node)
    try:
        host, port = base.removeprefix("http://").split(":")
        conn = http.client.HTTPConnection(host, int(port), timeout=10)
        conn.request("GET", f"/image/{record.work_id}/0")
        response = conn.getresponse()
        body = response.read()
        assert response.status == 200
        assert response.getheader("Content-Type") == "image/svg+xml"
        assert response.getheader(
            "Content-Security-Policy") == "sandbox"
        assert b"A Ilha" in body and b"alert" not in body
        conn.request("GET", f"/read/{record.work_id}")
        page = conn.getresponse().read().decode("utf-8")
        assert f"/image/{record.work_id}/0" in page
        assert "Capa do livro" in page
    finally:
        server.shutdown()
        server.server_close()
