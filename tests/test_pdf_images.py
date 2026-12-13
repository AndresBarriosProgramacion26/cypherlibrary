"""PDF images in the reader: painted raster images, vetted by header.

An illustrated or scanned PDF used to open as text alone — a scan
as nothing at all. Now the images each page paints are listed in
invocation order and served by index: JPEG streams as they are
(magic bytes checked), raw/Flate samples re-encoded as PNG here.
The book is untrusted, so dimensions, pixels, count, and served
size are capped, unsupported codecs are not listed rather than
shown broken, and an index can never name an arbitrary object.
"""

import base64
import http.client
import struct
import zlib

from cypherlibrary import (
    Identity,
    Node,
    extract_pdf_image,
    extract_pdf_text,
    serve_reader_in_thread,
)
from cypherlibrary import pdf_text
from cypherlibrary.reader import Reader

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9"


def make_pdf(objects, root=1):
    out = [b"%PDF-1.7\n"]
    for number in sorted(objects):
        value = objects[number]
        out.append(b"%d 0 obj\n" % number)
        if isinstance(value, tuple):
            dictionary, stream = value
            out.append(dictionary + b"\nstream\n" + stream
                       + b"\nendstream\n")
        else:
            out.append(value + b"\n")
        out.append(b"endobj\n")
    out.append(b"trailer\n<< /Root %d 0 R >>\n%%%%EOF\n" % root)
    return b"".join(out)


def image_obj(width, height, space, bits, stream, extra=b"",
              filter_name=None):
    dictionary = (
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
        b"/ColorSpace %s /BitsPerComponent %d /Length %d %s %s >>"
        % (width, height, space, bits, len(stream),
           b"/Filter /" + filter_name if filter_name else b"", extra))
    return dictionary, stream


def book(pages, extra=None):
    """pages: list of (content bytes, {name: object number})."""
    objects = {1: b"<< /Type /Catalog /Pages 2 0 R >>"}
    kids = []
    for index, (content, xobjects) in enumerate(pages):
        page_obj = 10 + index * 2
        content_obj = page_obj + 1
        kids.append(b"%d 0 R" % page_obj)
        names = b" ".join(b"/%s %d 0 R" % (name, ref)
                           for name, ref in xobjects.items())
        objects[page_obj] = (
            b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R "
            b"/Resources << /XObject << %s >> >> >>"
            % (content_obj, names))
        objects[content_obj] = (b"<< /Length %d >>" % len(content),
                                content)
    objects[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(kids), len(pages))
    objects.update(extra or {})
    return make_pdf(objects)


def png_pixels(data):
    """(width, height, color type, unfiltered rows) of our PNGs."""
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    idat = b""
    width = height = color_type = None
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color_type = struct.unpack(
                ">IIBB", payload[:10])
            assert depth == 8
        elif kind == b"IDAT":
            idat += payload
        pos += 12 + length
    raw = zlib.decompress(idat)
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    stride = width * channels
    rows = []
    for y in range(height):
        row = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        assert row[0] == 0
        rows.append(row[1:])
    return width, height, color_type, rows


# 2x2 RGB, Flate with PNG predictors: row 0 Sub, row 1 Up.
RGB_ROWS = [bytes((255, 0, 0, 0, 255, 0)), bytes((0, 0, 255, 255, 255, 0))]
PREDICTED = bytes((1, 255, 0, 0, 1, 255, 0,   # Sub: +left pixel
                   2, 1, 0, 255, 255, 0, 0))  # Up: +row above


def illustrated():
    return book(
        [
            (b"BT (Capitulo) Tj ET q /Foto Do Q q /Mapa Do Q",
             {b"Foto": 30, b"Mapa": 31, b"Oculta": 32, b"Foto2000": 33}),
            (b"q /Foto Do Q", {b"Foto": 30}),  # same image again
        ],
        extra={
            30: image_obj(4, 3, b"/DeviceRGB", 8, JPEG,
                          filter_name=b"DCTDecode"),
            31: image_obj(2, 2, b"/DeviceRGB", 8,
                          zlib.compress(PREDICTED),
                          extra=b"/DecodeParms << /Predictor 15 "
                                b"/Columns 2 /Colors 3 >>",
                          filter_name=b"FlateDecode"),
            32: image_obj(1, 1, b"/DeviceGray", 8, b"\x80"),  # uninvoked
            33: image_obj(1, 1, b"/DeviceRGB", 8, b"junk",
                          filter_name=b"JPXDecode"),  # not decoded here
        })


def test_images_listed_in_invocation_order_and_served_by_index():
    pdf = illustrated()
    text = extract_pdf_text(pdf)
    assert [(i.index, i.width, i.height) for i in text.images] == [
        (0, 4, 3), (1, 2, 2)]
    assert [i.index for i in text.pages[0].images] == [0, 1]
    assert [i.index for i in text.pages[1].images] == [0]  # reused
    assert extract_pdf_image(pdf, 0) == (JPEG, "image/jpeg")
    served = extract_pdf_image(pdf, 1)
    assert served is not None and served[1] == "image/png"
    assert png_pixels(served[0]) == (2, 2, 2, RGB_ROWS)
    assert extract_pdf_image(pdf, 2) is None
    assert extract_pdf_image(pdf, -1) is None
    assert extract_pdf_image(b"not a pdf", 0) is None


def test_scanned_page_reads_as_its_image():
    # 8x2, 1-bit gray, inverted decode (the usual scan shape):
    # bits 10101010 / 01010101 with /Decode [1 0] flip to ink=0.
    pdf = book(
        [(b"q 612 0 0 792 0 0 cm /Scan Do Q", {b"Scan": 30})],
        extra={30: image_obj(
            8, 2, b"/DeviceGray", 1,
            zlib.compress(bytes((0b10101010, 0b01010101))),
            extra=b"/Decode [1 0]", filter_name=b"FlateDecode")})
    text = extract_pdf_text(pdf)
    assert not text.has_text and len(text.images) == 1
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    assert png_pixels(served[0]) == (
        8, 2, 0,
        [bytes((0, 255) * 4), bytes((255, 0) * 4)])


def test_indexed_palette_and_smask_alpha():
    palette = bytes((255, 0, 0, 0, 0, 255))  # red, blue
    pdf = book(
        [(b"q /Im Do Q", {b"Im": 30})],
        extra={
            30: image_obj(
                2, 1, b"[/Indexed /DeviceRGB 1 <" +
                palette.hex().encode() + b">]", 8, bytes((0, 1)),
                extra=b"/SMask 31 0 R"),
            31: image_obj(2, 1, b"/DeviceGray", 8, bytes((255, 128))),
        })
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    assert png_pixels(served[0]) == (
        2, 1, 6, [bytes((255, 0, 0, 255, 0, 0, 255, 128))])


def test_cmyk_16bit_and_tiff_predictor():
    cmyk = book(
        [(b"q /Im Do Q", {b"Im": 30})],
        extra={30: image_obj(1, 1, b"/DeviceCMYK", 8,
                             bytes((0, 255, 255, 0)))})
    served = extract_pdf_image(cmyk, 0)
    assert served is not None
    assert png_pixels(served[0]) == (1, 1, 2, [bytes((255, 0, 0))])

    gray16 = book(
        [(b"q /Im Do Q", {b"Im": 30})],
        extra={30: image_obj(2, 1, b"/DeviceGray", 16,
                             bytes((0x80, 0xFF, 0x40, 0x00)))})
    served = extract_pdf_image(gray16, 0)
    assert served is not None
    assert png_pixels(served[0]) == (2, 1, 0, [bytes((0x80, 0x40))])

    # TIFF predictor: second pixel stored as difference from first.
    tiff = book(
        [(b"q /Im Do Q", {b"Im": 30})],
        extra={30: image_obj(
            2, 1, b"/DeviceRGB", 8,
            zlib.compress(bytes((10, 20, 30, 5, 5, 5))),
            extra=b"/DecodeParms << /Predictor 2 /Columns 2 "
                  b"/Colors 3 >>",
            filter_name=b"FlateDecode")})
    served = extract_pdf_image(tiff, 0)
    assert served is not None
    assert png_pixels(served[0]) == (
        2, 1, 2, [bytes((10, 20, 30, 15, 25, 35))])


def test_ascii85_wrapped_jpeg_and_flate():
    wrapped_jpeg = book(
        [(b"q /Im Do Q", {b"Im": 30})],
        extra={30: (b"<< /Type /XObject /Subtype /Image /Width 4 "
                    b"/Height 3 /ColorSpace /DeviceRGB "
                    b"/BitsPerComponent 8 "
                    b"/Filter [/ASCII85Decode /DCTDecode] >>",
                    base64.a85encode(JPEG, adobe=True))})
    assert extract_pdf_image(wrapped_jpeg, 0) == (JPEG, "image/jpeg")


def test_hostile_headers_not_listed_and_bad_streams_not_served():
    pdf = book(
        [(b"q /Fake Do Q q /Huge Do Q q /Mask Do Q q /Short Do Q",
          {b"Fake": 30, b"Huge": 31, b"Mask": 32, b"Short": 33})],
        extra={
            # Claimed JPEG, HTML bytes: never listed, never served.
            30: image_obj(4, 3, b"/DeviceRGB", 8,
                          b"<script>alert(1)</script>",
                          filter_name=b"DCTDecode"),
            # Dimension/pixel caps refuse the header outright.
            31: image_obj(20000, 20000, b"/DeviceRGB", 8, b"tiny",
                          filter_name=b"FlateDecode"),
            # An eight-bit image mask claims a stencil it cannot
            # be (a real one-bit stencil is served; see
            # test_pdf_image_mask.py).
            32: image_obj(8, 8, b"/DeviceGray", 8, b"\xff" * 64,
                          extra=b"/ImageMask true"),
            # Listed on its header, but the data is shorter than
            # the header promises: serving refuses.
            33: image_obj(10, 10, b"/DeviceRGB", 8,
                          zlib.compress(b"\x00" * 10),
                          filter_name=b"FlateDecode"),
        })
    text = extract_pdf_text(pdf)
    assert [(i.index, i.width) for i in text.images] == [(0, 10)]
    assert extract_pdf_image(pdf, 0) is None


def test_image_count_cap(monkeypatch):
    monkeypatch.setattr(pdf_text, "MAX_IMAGES", 1)
    text = extract_pdf_text(illustrated())
    assert len(text.images) == 1 and text.truncated


def test_reader_shows_scanned_pdf_images(tmp_path):
    pdf = book(
        [(b"q /Scan Do Q", {b"Scan": 30})],
        extra={30: image_obj(2, 1, b"/DeviceGray", 8,
                             bytes((0, 255)))})
    node = Node(name="shelf", path=tmp_path / "shelf")
    record = node.add_work(pdf, Identity.generate(), title="Scan",
                           format="pdf", license="public domain")
    reader = Reader(node)
    page = reader.read_page(record.work_id).decode()
    assert f"/image/{record.work_id}/0" in page
    assert "page images it paints" in page
    served = reader.pdf_image(record.work_id, 0)
    assert served is not None and served[1] == "image/png"
    assert reader.pdf_image(record.work_id, 9) is None
    assert reader.epub_image(record.work_id, 0) is None

    server, base = serve_reader_in_thread(node)
    try:
        host, port = base.removeprefix("http://").split(":")
        connection = http.client.HTTPConnection(host, int(port),
                                                timeout=5)
        connection.request("GET", f"/image/{record.work_id}/0")
        response = connection.getresponse()
        body = response.read()
        assert response.status == 200
        assert response.getheader("Content-Type") == "image/png"
        assert response.getheader("X-Content-Type-Options") == "nosniff"
        assert body == served[0]
    finally:
        server.shutdown()
        server.server_close()


def test_images_sit_where_the_page_paints_them():
    # Text, picture, text, picture, text: the flow keeps that
    # order instead of moving every figure to the page's end.
    pdf = book(
        [(b"BT (Antes) Tj ET q /Foto Do Q "
          b"BT (Meio) Tj ET q /Mapa Do Q "
          b"BT (Depois) Tj ET q /Foto Do Q",
          {b"Foto": 30, b"Mapa": 31})],
        extra={
            30: image_obj(4, 3, b"/DeviceRGB", 8, JPEG,
                          filter_name=b"DCTDecode"),
            31: image_obj(2, 2, b"/DeviceRGB", 8,
                          zlib.compress(PREDICTED),
                          extra=b"/DecodeParms << /Predictor 15 "
                                b"/Columns 2 /Colors 3 >>",
                          filter_name=b"FlateDecode"),
        })
    page = extract_pdf_text(pdf).pages[0]
    # The second painting of Foto keeps its first place only.
    assert [b if isinstance(b, str) else b.index
            for b in page.blocks] == ["Antes", 0, "Meio", 1, "Depois"]
    assert page.lines == ["Antes", "Meio", "Depois"]
    assert [i.index for i in page.images] == [0, 1]
    # The flow's images are the very objects in the image list.
    assert page.blocks[1] is page.images[0]
    assert page.blocks[3] is page.images[1]


def test_unservable_painting_vanishes_from_the_flow():
    pdf = book(
        [(b"BT (Antes) Tj ET q /Fake Do Q BT (Depois) Tj ET",
          {b"Fake": 30})],
        extra={30: image_obj(4, 3, b"/DeviceRGB", 8,
                             b"<script>alert(1)</script>",
                             filter_name=b"DCTDecode")})
    page = extract_pdf_text(pdf).pages[0]
    assert page.blocks == ["Antes", "Depois"]
    assert page.images == []


def test_shown_string_mentioning_do_paints_nothing():
    # The words "/Foto Do" inside shown text are text, not a
    # painting: the image is neither listed nor placed.
    pdf = book(
        [(b"BT (veja /Foto Do aqui) Tj ET", {b"Foto": 30})],
        extra={30: image_obj(4, 3, b"/DeviceRGB", 8, JPEG,
                             filter_name=b"DCTDecode")})
    text = extract_pdf_text(pdf)
    assert text.images == []
    assert text.pages[0].blocks == ["veja /Foto Do aqui"]
    assert extract_pdf_image(pdf, 0) is None


def test_image_after_text_cap_keeps_its_index(monkeypatch):
    # Registration ignores the text budget, so an image painted
    # after the cap is listed under the same index the serving
    # path re-derives — indices never drift between the two.
    monkeypatch.setattr(pdf_text, "MAX_TEXT_CHARS", 5)
    pdf = book(
        [(b"BT (123456789) Tj ET q /Foto Do Q", {b"Foto": 30}),
         (b"q /Mapa Do Q", {b"Mapa": 31})],
        extra={
            30: image_obj(4, 3, b"/DeviceRGB", 8, JPEG,
                          filter_name=b"DCTDecode"),
            31: image_obj(2, 2, b"/DeviceRGB", 8,
                          zlib.compress(PREDICTED),
                          extra=b"/DecodeParms << /Predictor 15 "
                                b"/Columns 2 /Colors 3 >>",
                          filter_name=b"FlateDecode"),
        })
    text = extract_pdf_text(pdf)
    assert text.truncated
    assert [i.index for i in text.images] == [0, 1]
    assert extract_pdf_image(pdf, 0) == (JPEG, "image/jpeg")
    served = extract_pdf_image(pdf, 1)
    assert served is not None and served[1] == "image/png"


def test_reader_places_pdf_figures_in_flow_order(tmp_path):
    pdf = book(
        [(b"BT (Antes) Tj ET q /Foto Do Q BT (Depois) Tj ET",
          {b"Foto": 30})],
        extra={30: image_obj(4, 3, b"/DeviceRGB", 8, JPEG,
                             filter_name=b"DCTDecode")})
    node = Node(name="shelf", path=tmp_path / "shelf")
    record = node.add_work(pdf, Identity.generate(), title="Ilustrado",
                           format="pdf", license="public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert page.index("Antes") < page.index(
        f"/image/{record.work_id}/0") < page.index("Depois")
    assert "shown where the page paints them" in page
    assert "shown at its end" not in page
