"""EPUB figure captions: ``<figure>``/``<figcaption>`` keep
the caption attached to what it captions — a picture, a
code listing, a table. Flattened, the caption read as a
loose paragraph detached from its figure, and the reader,
seeing only an image, invented a second caption from the
image's alternative text beside the book's own.
Extraction keeps one ``EpubFigure`` group (the first
``<figcaption>`` child is the caption, kept where the book
places it — before the content, after it, or between
blocks; a second figcaption is ordinary content; a figure
stating no caption is not grouped at all), the plain text
reads content and caption in that order so full-text
search agrees with what the reader shows, and the reader
rebuilds a bare ``<figure>``/``<figcaption>`` — no attribute
or style is read, and an image inside shows its
alternative text only as alternative text. Emphasis,
vetted internal links, and images in the caption or the
content survive, hidden figures/captions/content stay
hidden (a stated but hidden or empty caption still groups
the figure, so no caption is invented in its place),
empty figures are dropped and nesting is capped so a
hostile chapter cannot flood the page with figure boxes,
a figure in a table cell or caption flattens into it, and
XHTML and the HTML fallback read it the same way (sloppy
HTML closing a figure with its item, an unclosed figure
ending with its chapter)."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubFigure, EpubLink
from cypherlibrary.reader import Reader

from tests.test_epub_images import PNG
from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book

IMG_ITEM = ('<item id="img" href="images/mapa.png" '
            'media-type="image/png"/>')


def book(body, chapters=()):
    return make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body)),
         *chapters],
        manifest_extra=IMG_ITEM,
        files_extra={"OEBPS/images/mapa.png": PNG})


def blocks(body, chapters=()):
    found = extract_epub_text(book(body, chapters))
    return found.chapters[0].blocks


def page(body, chapters=()):
    node = Node(name="figure-shelf")
    record = node.add_work(
        book(body, chapters), Identity.generate(),
        title="Livro", format="epub", license="Public domain")
    return Reader(node).read_page(record.work_id).decode()


def test_caption_attached_and_alt_not_shown_twice():
    found = blocks(
        "<p>antes</p>"
        '<figure class="fig" onclick="alert(1)">'
        '<img src="images/mapa.png" alt="Mapa alt"/>'
        '<figcaption title="evil">Legenda do <em>mapa</em>.'
        "</figcaption></figure><p>depois</p>")
    assert [str(block) for block in found] == [
        "antes", "Legenda do mapa.", "depois"]
    figure = found[1]
    assert isinstance(figure, EpubFigure)
    assert figure.caption_text == "Legenda do mapa."
    assert figure.caption_at == 1
    assert [(image.index, image.alt)
            for image in figure.blocks] == [(0, "Mapa alt")]
    html = page(
        '<figure onclick="alert(1)">'
        '<img src="images/mapa.png" alt="Mapa alt"/>'
        "<figcaption>Legenda do mapa.</figcaption></figure>")
    # One caption, the book's own; the alternative text
    # stays alternative text, never a second caption.
    assert html.count("<figcaption>") == 1
    assert ("<figcaption><p>Legenda do mapa.</p>"
            "</figcaption></figure>") in html
    assert 'alt="Mapa alt"' in html
    assert "<figcaption>Mapa alt</figcaption>" not in html
    assert "onclick" not in html and "alert(1)" not in html
    # Even when caption and alternative text say the same
    # words, they show once.
    html = page(
        '<figure><img src="images/mapa.png" '
        'alt="Mesma legenda"/>'
        "<figcaption>Mesma legenda</figcaption></figure>")
    assert html.count("Mesma legenda</p>") == 1
    assert html.count("<figcaption>") == 1
    # A figure stating no caption is not grouped: its image
    # reads in the flow as before, alternative text shown
    # as its caption by the reader.
    found = blocks(
        '<figure><img src="images/mapa.png" alt="Só alt"/>'
        "</figure>")
    assert not any(isinstance(block, EpubFigure)
                   for block in found)
    assert "<figcaption>Só alt</figcaption>" in page(
        '<figure><img src="images/mapa.png" alt="Só alt"/>'
        "</figure>")


def test_caption_position_and_content_kinds():
    # Caption first, caption in the middle: kept where the
    # book places it, in the text and on the page.
    found = blocks(
        "<figure><figcaption>primeiro</figcaption>"
        "<p>conteúdo</p></figure>"
        "<figure><p>um</p><figcaption>meio</figcaption>"
        "<p>dois</p></figure>")
    assert [str(block) for block in found] == [
        "primeiro\nconteúdo", "um\nmeio\ndois"]
    assert found[0].caption_at == 0
    assert found[1].caption_at == 1
    html = page(
        "<figure><figcaption>primeiro</figcaption>"
        "<p>conteúdo</p></figure>")
    assert ("<figure><figcaption><p>primeiro</p>"
            "</figcaption><p>conteúdo</p></figure>") in html
    # Code and table figures caption the same way; a
    # caption may itself hold paragraphs and a list.
    found = blocks(
        "<figure><pre>x = 1</pre>"
        "<figcaption>Listagem um.</figcaption></figure>"
        "<figure><table><tr><td>a</td><td>b</td></tr>"
        "</table><figcaption>Tabela um.</figcaption>"
        "</figure>"
        "<figure><p>x</p><figcaption><p>legenda</p>"
        "<ul><li>um</li><li>dois</li></ul></figcaption>"
        "</figure>")
    assert [str(block) for block in found] == [
        "x = 1\nListagem um.",
        "a | b\nTabela um.",
        "x\nlegenda\num\ndois",
    ]
    assert found[0].blocks[0].kind == "pre"
    assert found[1].blocks[0].kind == "tr"
    html = page(
        "<figure><pre>x = 1</pre>"
        "<figcaption>Listagem um.</figcaption></figure>")
    assert ("<figure><pre>x = 1</pre><figcaption>"
            "<p>Listagem um.</p></figcaption></figure>") in html
    # Several images share the one caption.
    data = book(
        '<figure><img src="images/mapa.png" alt="a"/>'
        '<img src="images/mapa.png" alt="b"/>'
        "<figcaption>ambas</figcaption></figure>")
    found = extract_epub_text(data)
    assert [(image.index, image.alt)
            for image in found.chapters[0].images] == [
        (0, "a"), (1, "b")]


def test_second_stray_and_nested_caption():
    # A second figcaption is ordinary content, inside the
    # figure after the caption; a figcaption nested in a
    # container is not the caption at all, so the figure
    # states none and is not grouped.
    found = blocks(
        "<figure><p>x</p><figcaption>primeira</figcaption>"
        "<figcaption>segunda</figcaption></figure>")
    assert str(found[0]) == "x\nprimeira\nsegunda"
    assert found[0].caption_text == "primeira"
    assert [str(block) for block in found[0].blocks] == [
        "x", "segunda"]
    found = blocks(
        "<figure><p>x</p><div><figcaption>não é legenda"
        "</figcaption></div></figure>")
    assert [str(block) for block in found] == [
        "x", "não é legenda"]
    assert not any(isinstance(block, EpubFigure)
                   for block in found)
    # A stray figcaption outside any figure is an ordinary
    # paragraph where it sits.
    found = blocks("<p>a</p><figcaption>solta</figcaption>"
                   "<p>b</p>")
    assert [str(block) for block in found] == [
        "a", "solta", "b"]
    # A caption with nothing else is still the author's
    # caption, kept as a figure.
    found = blocks(
        "<figure><figcaption>só legenda</figcaption>"
        "</figure>")
    assert isinstance(found[0], EpubFigure)
    assert str(found[0]) == "só legenda"


def test_nested_containers_and_list_items():
    found = blocks(
        "<ul><li>item <figure><p>x</p>"
        "<figcaption>legenda</figcaption></figure></li>"
        "<li>dois</li></ul>"
        "<div><figure><figure><p>dentro</p>"
        "<figcaption>legenda dentro</figcaption></figure>"
        "<figcaption>legenda fora</figcaption></figure>"
        "</div>")
    assert [str(block) for block in found] == [
        "item", "x\nlegenda", "dois",
        "dentro\nlegenda dentro\nlegenda fora"]
    inner = found[3].blocks[0]
    assert isinstance(inner, EpubFigure)
    assert inner.caption_text == "legenda dentro"
    html = page(
        "<figure><figure><p>dentro</p>"
        "<figcaption>legenda dentro</figcaption></figure>"
        "<figcaption>legenda fora</figcaption></figure>")
    assert ("<figure><figure><p>dentro</p><figcaption>"
            "<p>legenda dentro</p></figcaption></figure>"
            "<figcaption><p>legenda fora</p></figcaption>"
            "</figure>") in html
    # A figure inside a paragraph splits it where it sits;
    # a figure in a section, and a section in a caption,
    # keep their groups.
    found = blocks(
        "<p>antes <figure><p>x</p>"
        "<figcaption>legenda</figcaption></figure> depois</p>"
        "<details><summary>s</summary><figure><p>y</p>"
        "<figcaption>legenda y</figcaption></figure>"
        "</details>"
        "<figure><p>z</p><figcaption>legenda "
        "<details><summary>mais</summary><p>detalhe</p>"
        "</details></figcaption></figure>")
    assert [str(block) for block in found] == [
        "antes", "x\nlegenda", "depois",
        "s\ny\nlegenda y",
        "z\nlegenda\nmais\ndetalhe"]


def test_links_emphasis_and_images_survive():
    body = (
        '<figure><img src="images/mapa.png" alt="mapa"/>'
        '<figcaption>veja <a href="cap2.xhtml">notas</a> '
        '<em>bem</em> <img src="images/mapa.png" '
        'alt="selo"/></figcaption>'
        '<p>conteúdo <a href="https://example.invalid/">'
        "externo</a></p></figure>")
    data = book(body, chapters=[
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>"))])
    found = extract_epub_text(data)
    figure = found.chapters[0].blocks[0]
    assert str(figure) == "veja notas bem\nconteúdo externo"
    # Images in the content and in the caption are vetted
    # and addressed in reading order, like any other.
    assert [(image.index, image.alt)
            for image in found.chapters[0].images] == [
        (0, "mapa"), (1, "selo")]
    links = [segment for block in figure.caption_blocks
             if hasattr(block, "segments")
             for segment in block.segments
             if isinstance(segment, EpubLink)]
    assert [(link.text, link.chapter, link.href)
            for link in links] == [("notas", 1, "")]
    node = Node(name="figure-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro",
        format="epub", license="Public domain")
    html = Reader(node).read_page(record.work_id).decode()
    assert ('<figcaption><p>veja <a href="#chapter-1">'
            "notas</a> <em>bem</em></p>") in html
    assert 'alt="mapa"' in html and 'alt="selo"' in html
    # The external link keeps its words and loses its click.
    assert "<p>conteúdo externo</p>" in html
    assert "example.invalid" not in html
    # A picture that does not vet (external, missing) drops
    # out; the caption and words stay, grouped.
    found = blocks(
        '<figure><img src="https://example.invalid/x.png" '
        'alt="ext"/><figcaption>legenda</figcaption>'
        "</figure>")
    assert isinstance(found[0], EpubFigure)
    assert str(found[0]) == "legenda"
    assert found[0].blocks == []


def test_hidden_figure_caption_and_content_stay_hidden():
    found = blocks(
        "<p>a</p>"
        '<figure style="display:none"><p>x</p>'
        "<figcaption>legenda</figcaption></figure>"
        '<figure hidden="hidden"><p>x</p>'
        "<figcaption>legenda</figcaption></figure><p>b</p>")
    assert [str(block) for block in found] == ["a", "b"]
    # A hidden or empty caption leaves the figure grouped
    # with no caption blocks: the book stated its caption,
    # so the reader invents none from alternative text.
    for caption in (
            '<figcaption hidden="hidden">legenda</figcaption>',
            '<figcaption style="display:none">legenda'
            "</figcaption>",
            '<figcaption style="visibility:hidden">legenda'
            "</figcaption>",
            "<figcaption></figcaption>"):
        found = blocks(
            '<figure><img src="images/mapa.png" alt="alt"/>'
            f"{caption}</figure>")
        assert isinstance(found[0], EpubFigure)
        assert found[0].caption_blocks == []
        assert str(found[0]) == ""
    html = page(
        '<figure><img src="images/mapa.png" alt="alt"/>'
        '<figcaption style="display:none">oculta'
        "</figcaption></figure>")
    assert "<figcaption>" not in html
    assert "oculta" not in html
    # Hidden content stays out; the caption still shows.
    found = blocks(
        '<figure><p style="display:none">segredo</p>'
        "<p>visível</p><figcaption>legenda</figcaption>"
        "</figure>")
    assert str(found[0]) == "visível\nlegenda"
    # Stylesheet rules hide it the same way.
    found = linked(
        '<figure class="gone"><p>x</p>'
        "<figcaption>legenda</figcaption></figure><p>b</p>",
        ".gone { display: none; }")
    assert [str(block) for block in found.chapters[0].blocks] == ["b"]
    found = linked(
        "<figure><p>x</p>"
        '<figcaption class="invis">legenda</figcaption>'
        "</figure>",
        ".invis { visibility: hidden; }")
    assert found.chapters[0].blocks[0].caption_blocks == []
    # Skipped markup states nothing.
    found = blocks(
        "<p>a</p><nav><figure><p>x</p>"
        "<figcaption>legenda</figcaption></figure></nav>"
        "<p>b</p>")
    assert [str(block) for block in found] == ["a", "b"]


def test_empty_dropped_and_nesting_capped():
    found = blocks(
        "<p>a</p><figure></figure>"
        "<figure><figcaption></figcaption></figure>"
        "<figure>   </figure>"
        "<figure><hr/><figcaption></figcaption></figure>"
        "<p>b</p>")
    assert [str(block) for block in found] == ["a", "b"]
    # Nesting past the cap flattens: the words survive, the
    # figure boxes do not multiply.
    inner = "<p>fundo</p>"
    for level in range(12, 0, -1):
        inner = (f"<figure>{inner}"
                 f"<figcaption>nível {level}</figcaption>"
                 "</figure>")
    found = blocks(inner)

    def count(block):
        if not isinstance(block, EpubFigure):
            return 0
        return 1 + sum(count(child) for child in
                       [*block.caption_blocks, *block.blocks])

    assert count(found[0]) == 8
    assert "nível 12" in str(found[0])
    assert str(found[0]).endswith("nível 1")


def test_figure_in_table_cell_and_caption_flattens():
    found = blocks(
        "<table><tr><td><figure><p>x</p>"
        "<figcaption>legenda</figcaption></figure></td>"
        "<td>z</td></tr></table>")
    assert [str(block) for block in found] == ["x legenda | z"]
    assert not any(isinstance(block, EpubFigure)
                   for block in found)
    found = blocks(
        "<table><caption>tabela <figure><p>x</p>"
        "<figcaption>legenda</figcaption></figure></caption>"
        "<tr><td>x</td></tr></table>")
    assert [str(block) for block in found] == [
        "tabela x legenda", "x"]
    # A table inside a figure keeps its rows.
    found = blocks(
        "<figure><table><tr><td>x</td><td>y</td></tr>"
        "</table><figcaption>legenda</figcaption></figure>")
    assert str(found[0]) == "x | y\nlegenda"
    assert found[0].blocks[0].kind == "tr"


def test_html_fallback_figures():
    sloppy = (
        "<html><head><title>Solto</title></head><body>"
        "<p>antes<figure>"
        '<img src="images/mapa.png" alt="alt">'
        "<figcaption>legenda</figcaption></figure>"
        "<p>depois"
        "<ul><li>um <figure><p>x<figcaption>legenda item"
        "</figcaption></figure><li>dois</ul>"
        "<figure><figcaption>primeiro<p>conteúdo</figure>"
        "<figure><p>x<figcaption>uma</figcaption>"
        "<figcaption>duas</figcaption></figure>"
        "<table><tr><td><figure>x<figcaption>legenda"
        "</figcaption></figure></td><td>z</td></tr></table>"
        "<script><figure><p>x</p><figcaption>legenda"
        "</figcaption></figure></script>"
        "</body></html>")
    found = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)],
        manifest_extra=IMG_ITEM,
        files_extra={"OEBPS/images/mapa.png": PNG}))
    found = found.chapters[0].blocks
    assert [str(block) for block in found] == [
        "antes",
        "legenda",
        "depois",
        "um",
        "x\nlegenda item",
        "dois",
        "primeiro\nconteúdo",
        "x\numa\nduas",
        "x legenda | z",
    ]
    assert isinstance(found[1], EpubFigure)
    assert found[1].caption_at == 1
    # An unclosed figure ends with its chapter, caption
    # included; a hidden caption is still the caption, so
    # the second figcaption stays ordinary content.
    found = extract_epub_text(make_book([(
        "c1", "cap1.html",
        "<html><body><figure><p>x<figcaption>legenda"
        "</figcaption>sem fechar<p>segundo</body></html>")]))
    assert [str(block) for block in found.chapters[0].blocks] == [
        "x\nlegenda\nsem fechar\nsegundo"]
    found = extract_epub_text(make_book([(
        "c1", "cap1.html",
        '<html><body><figure><p>x'
        '<figcaption style="display:none">oculta'
        "</figcaption><figcaption>segunda</figcaption>"
        "</figure></body></html>")]))
    figure = found.chapters[0].blocks[0]
    assert figure.caption_blocks == []
    assert [str(block) for block in figure.blocks] == [
        "x", "segunda"]
    # A section the figure left unclosed ends with the
    # figure, and the other way round.
    found = extract_epub_text(make_book([(
        "c1", "cap1.html",
        "<html><body><figure><p>x<figcaption>legenda"
        "</figcaption><details><summary>s</summary>c"
        "</figure><p>depois</body></html>")]))
    assert [str(block) for block in found.chapters[0].blocks] == [
        "x\nlegenda\ns\nc", "depois"]
    found = extract_epub_text(make_book([(
        "c1", "cap1.html",
        "<html><body><details><summary>s</summary>"
        "<figure><p>x<figcaption>legenda</figcaption>"
        "</details><p>depois</body></html>")]))
    assert [str(block) for block in found.chapters[0].blocks] == [
        "s\nx\nlegenda", "depois"]


def test_attributes_state_nothing_and_text_is_escaped():
    html = page(
        '<figure class="fig" style="color: rgb(255, 0, 0)" '
        'onclick="alert(1)"><p>&lt;b&gt;negrito&lt;/b&gt;'
        '</p><figcaption title="evil" '
        'onmouseover="alert(2)">'
        "&lt;script&gt;alert(3)&lt;/script&gt;</figcaption>"
        "</figure>")
    assert ("<figure><p>&lt;b&gt;negrito&lt;/b&gt;</p>"
            "<figcaption><p>&lt;script&gt;alert(3)"
            "&lt;/script&gt;</p></figcaption></figure>") in html
    assert "onclick" not in html and "evil" not in html
    assert "<script>alert(3)</script>" not in html
    # A hand-built empty figure renders nothing; junk
    # fields render only what the allowlist carries.
    node = Node(name="figure-shelf")
    reader = Reader(node)
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._figure_html(
        EpubFigure([], []), "work", state) == ""
    assert reader._figure_html(
        EpubFigure("junk", None, caption_at="yes"),
        "work", state) == ""


def test_reader_page_and_full_text_search_agree():
    node = Node(name="figure-shelf")
    record = node.add_work(
        book("<p>Texto antes.</p>"
             '<figure><img src="images/mapa.png" '
             'alt="Mapa alt"/>'
             "<figcaption>O mapa do tesouro enterrado."
             "</figcaption></figure>"),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    html = Reader(node).read_page(record.work_id).decode()
    assert ("<figcaption><p>O mapa do tesouro enterrado.</p>"
            "</figcaption></figure>") in html
    assert html.count("<figcaption>") == 1
    # Search reads the plain text: the caption is findable
    # with the figure it captions, not as a loose
    # paragraph, and the alternative text is not indexed
    # as shown words.
    report = node.search_full_text("tesouro")
    assert [hit.record.title for hit in report.hits] == ["Livro"]
    assert "tesouro enterrado" in report.hits[0].snippet
    assert node.search_full_text("alt").hits == []
