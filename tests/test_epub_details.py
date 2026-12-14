"""EPUB collapsible sections: ``<details>``/``<summary>`` keep
the label apart from the folded content — a spoiler, an
answer key, or an aside flattened into prose gives the
spoiler away and loses which words are the label.
Extraction keeps one ``EpubDetails`` group (the first
``<summary>`` child is the always-visible label wherever it
sits, a second summary is ordinary content, content stated
before the summary is still content shown after the label),
the plain text reads summary then content so full-text
search agrees with what the reader shows once opened, and
the reader rebuilds a bare ``<details>``/``<summary>`` —
only the book's stated ``open`` rides along, no other
attribute or style is read, and the browser's own
disclosure folds the content with no script. Emphasis,
vetted internal links, and images inside the summary or the
content survive, hidden sections/labels/content stay
hidden, empty sections are dropped and nesting is capped
so a hostile chapter cannot flood the page with widgets, a
section in a table cell or caption flattens into it, and
XHTML and the HTML fallback read it the same way (sloppy
HTML closing a section with its item, an unclosed section
ending with its chapter)."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubDetails, EpubLink
from cypherlibrary.reader import Reader

from tests.test_epub_images import PNG
from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def page(body, chapters=()):
    node = Node(name="details-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", chapter("Capítulo", body)),
                   *chapters]),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    return Reader(node).read_page(record.work_id).decode()


def test_summary_label_content_and_open_state():
    found = blocks(
        "<p>antes</p>"
        '<details open="open" onclick="alert(1)" class="spoiler">'
        '<summary title="evil">Resposta <em>curta</em></summary>'
        "<p>segredo revelado</p><ul><li>um</li><li>dois</li></ul>"
        "</details>"
        "<details><summary>fechado</summary><p>guardado</p>"
        "</details><p>depois</p>")
    assert [str(block) for block in found] == [
        "antes",
        "Resposta curta\nsegredo revelado\num\ndois",
        "fechado\nguardado",
        "depois",
    ]
    section = found[1]
    assert isinstance(section, EpubDetails)
    assert section.is_open is True
    assert section.summary_text == "Resposta curta"
    assert [str(block) for block in section.blocks] == [
        "segredo revelado", "um", "dois"]
    assert found[2].is_open is False
    # ``open`` is a boolean attribute: its presence states
    # open, whatever value the book wrote.
    assert blocks(
        '<details open="false"><summary>s</summary><p>c</p>'
        "</details>")[0].is_open is True
    html = page(
        '<details open onclick="alert(1)"><summary>Resposta '
        "<em>curta</em></summary><p>segredo</p></details>"
        "<details><summary>fechado</summary><p>guardado</p>"
        "</details>")
    assert ("<details open><summary>Resposta <em>curta</em>"
            "</summary><p>segredo</p></details>") in html
    assert ("<details><summary>fechado</summary>"
            "<p>guardado</p></details>") in html
    assert "onclick" not in html and "alert(1)" not in html


def test_missing_duplicate_and_late_summary():
    # No summary: no label blocks, the reader rebuilds the
    # section without one and the browser supplies its own
    # default label.
    found = blocks("<details><p>sem rótulo</p></details>")
    assert found[0].summary_blocks == []
    assert str(found[0]) == "sem rótulo"
    assert "<details><p>sem rótulo</p></details>" in page(
        "<details><p>sem rótulo</p></details>")
    # Content before the summary is still content, shown
    # after the label; a second summary is ordinary content;
    # a summary nested in a container is not the label.
    found = blocks(
        "<details><p>antes do rótulo</p><summary>rótulo</summary>"
        "<summary>segundo</summary><p>depois</p></details>")
    assert found[0].summary_text == "rótulo"
    assert [str(block) for block in found[0].blocks] == [
        "antes do rótulo", "segundo", "depois"]
    assert str(found[0]) == (
        "rótulo\nantes do rótulo\nsegundo\ndepois")
    found = blocks(
        "<details><div><summary>não é rótulo</summary></div>"
        "<p>conteúdo</p></details>")
    assert found[0].summary_blocks == []
    assert [str(block) for block in found[0].blocks] == [
        "não é rótulo", "conteúdo"]
    # A stray summary outside any section is an ordinary
    # paragraph where it sits.
    found = blocks("<p>a</p><summary>solto</summary><p>b</p>")
    assert [str(block) for block in found] == ["a", "solto", "b"]
    assert not any(isinstance(block, EpubDetails)
                   for block in found)


def test_nested_containers_and_list_items():
    found = blocks(
        "<ul><li>item <details><summary>mais</summary>"
        "<p>detalhe</p></details></li><li>dois</li></ul>"
        "<div><details><summary>fora</summary>"
        "<details><summary>dentro</summary><p>fundo</p>"
        "</details><p>meio</p></details></div>")
    assert [str(block) for block in found] == [
        "item", "mais\ndetalhe", "dois",
        "fora\ndentro\nfundo\nmeio"]
    outer = found[3]
    inner = outer.blocks[0]
    assert isinstance(inner, EpubDetails)
    assert inner.summary_text == "dentro"
    html = page(
        "<details><summary>fora</summary>"
        "<details><summary>dentro</summary><p>fundo</p>"
        "</details><p>meio</p></details>")
    assert ("<details><summary>fora</summary>"
            "<details><summary>dentro</summary><p>fundo</p>"
            "</details><p>meio</p></details>") in html
    # A section inside a paragraph splits it where it sits.
    found = blocks(
        "<p>antes <details><summary>s</summary><p>c</p>"
        "</details> depois</p>")
    assert [str(block) for block in found] == [
        "antes", "s\nc", "depois"]


def test_links_emphasis_and_images_survive():
    body = (
        '<details><summary>veja <a href="cap2.xhtml">notas</a> '
        '<img src="images/mapa.png" alt="mapa"/></summary>'
        '<p>conteúdo <a href="https://example.invalid/">'
        "externo</a></p>"
        '<img src="images/mapa.png" alt="outro"/></details>')
    data = make_book(
        [("c1", "cap1.xhtml", chapter("Um", body)),
         ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>"))],
        manifest_extra=(
            '<item id="img" href="images/mapa.png" '
            'media-type="image/png"/>'),
        files_extra={"OEBPS/images/mapa.png": PNG})
    book = extract_epub_text(data)
    section = book.chapters[0].blocks[0]
    assert str(section) == "veja notas\nconteúdo externo"
    # Images on the label and in the content are vetted and
    # addressed in reading order, like any other.
    assert [(image.index, image.alt)
            for image in book.chapters[0].images] == [
        (0, "mapa"), (1, "outro")]
    links = [segment for block in section.summary_blocks
             if hasattr(block, "segments")
             for segment in block.segments
             if isinstance(segment, EpubLink)]
    assert [(link.text, link.chapter, link.href)
            for link in links] == [("notas", 1, "")]
    node = Node(name="details-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    html = Reader(node).read_page(record.work_id).decode()
    assert '<summary>veja <a href="#chapter-1">notas</a> ' in html
    assert 'alt="mapa"' in html and 'alt="outro"' in html
    # The external link keeps its words and loses its click.
    assert "<p>conteúdo externo</p>" in html
    assert "example.invalid" not in html


def test_hidden_section_label_and_content_stay_hidden():
    found = blocks(
        "<p>a</p>"
        '<details style="display:none"><summary>s</summary>'
        "<p>c</p></details>"
        '<details hidden="hidden"><summary>s</summary>'
        "<p>c</p></details><p>b</p>")
    assert [str(block) for block in found] == ["a", "b"]
    # A hidden label leaves the section label-less; the
    # content is still folded, never flattened into view.
    for summary in (
            '<summary hidden="hidden">s</summary>',
            '<summary style="display:none">s</summary>',
            '<summary style="visibility:hidden">s</summary>',
            '<summary style="opacity: 0">s</summary>'):
        found = blocks(
            f"<details>{summary}<p>conteúdo</p></details>")
        assert found[0].summary_blocks == []
        assert str(found[0]) == "conteúdo"
    # Hidden content stays out; the label still shows.
    found = blocks(
        "<details><summary>rótulo</summary>"
        '<p style="display:none">segredo</p><p>visível</p>'
        "</details>")
    assert str(found[0]) == "rótulo\nvisível"
    # Stylesheet rules hide it the same way.
    book = linked(
        '<details class="gone"><summary>s</summary><p>c</p>'
        "</details><p>b</p>",
        ".gone { display: none; }")
    assert [str(block) for block in book.chapters[0].blocks] == ["b"]
    book = linked(
        '<details><summary class="invis">s</summary><p>c</p>'
        "</details>",
        ".invis { visibility: hidden; }")
    assert book.chapters[0].blocks[0].summary_blocks == []
    # Skipped markup states nothing.
    found = blocks(
        "<p>a</p><nav><details><summary>s</summary><p>c</p>"
        "</details></nav><p>b</p>")
    assert [str(block) for block in found] == ["a", "b"]


def test_empty_dropped_and_nesting_capped():
    found = blocks(
        "<p>a</p><details></details>"
        "<details><summary></summary></details>"
        "<details>   </details>"
        "<details><hr/></details><p>b</p>")
    assert [str(block) for block in found] == ["a", "b"]
    # A label with nothing to fold is still the author's
    # label, kept as a section.
    found = blocks("<details><summary>só rótulo</summary></details>")
    assert isinstance(found[0], EpubDetails)
    assert str(found[0]) == "só rótulo"
    # Nesting past the cap flattens: the words survive, the
    # widgets do not multiply.
    inner = "fundo"
    for level in range(12, 0, -1):
        inner = (f"<details><summary>nível {level}</summary>"
                 f"{inner}</details>")
    found = blocks(inner)

    def count(block):
        if not isinstance(block, EpubDetails):
            return 0
        return 1 + sum(count(child) for child in
                       [*block.summary_blocks, *block.blocks])

    assert count(found[0]) == 8
    assert "nível 12" in str(found[0])
    assert str(found[0]).endswith("fundo")


def test_section_in_table_cell_and_caption_flattens():
    found = blocks(
        "<table><tr><td><details><summary>rótulo</summary>"
        "conteúdo</details></td><td>z</td></tr></table>")
    assert [str(block) for block in found] == [
        "rótulo conteúdo | z"]
    assert not any(isinstance(block, EpubDetails)
                   for block in found)
    found = blocks(
        "<table><caption>legenda <details><summary>rótulo"
        "</summary>conteúdo</details></caption>"
        "<tr><td>x</td></tr></table>")
    assert [str(block) for block in found] == [
        "legenda rótulo conteúdo", "x"]
    # A table inside a section keeps its rows.
    found = blocks(
        "<details><summary>s</summary><table>"
        "<tr><td>x</td><td>y</td></tr></table></details>")
    assert str(found[0]) == "s\nx | y"
    assert found[0].blocks[0].kind == "tr"


def test_html_fallback_sections():
    sloppy = (
        "<html><head><title>Solto</title></head><body>"
        "<p>antes<details open><summary>Resposta <em>curta</em>"
        "<p>segredo<p>mais</details><p>depois"
        "<ul><li>um <details><summary>mais</summary>detalhe"
        "<li>dois</ul>"
        "<details><p>conteúdo antes<summary>rótulo</summary>"
        "<summary>segundo</summary>depois</details>"
        "<table><tr><td><details><summary>rótulo</summary>"
        "conteúdo</details></td><td>z</td></tr></table>"
        "<script><details><summary>s</summary>c</details>"
        "</script>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    found = book.chapters[0].blocks
    assert [str(block) for block in found] == [
        "antes",
        "Resposta curta\nsegredo\nmais",
        "depois",
        "um",
        "mais\ndetalhe",
        "dois",
        "rótulo\nconteúdo antes\nsegundo\ndepois",
        "rótulo conteúdo | z",
    ]
    assert found[1].is_open is True
    assert found[6].summary_text == "rótulo"
    # An unclosed section ends with its chapter, summary
    # included; a hidden label is still the label, so the
    # second summary stays ordinary content.
    book = extract_epub_text(make_book([(
        "c1", "cap1.html",
        "<html><body><details><summary>aberto</summary>"
        "sem fechar<p>segundo</body></html>")]))
    assert [str(block) for block in book.chapters[0].blocks] == [
        "aberto\nsem fechar\nsegundo"]
    book = extract_epub_text(make_book([(
        "c1", "cap1.html",
        '<html><body><details><summary style="display:none">s'
        "</summary><summary>segundo</summary><p>c</details>"
        "</body></html>")]))
    section = book.chapters[0].blocks[0]
    assert section.summary_blocks == []
    assert [str(block) for block in section.blocks] == [
        "segundo", "c"]


def test_attributes_state_nothing_and_text_is_escaped():
    html = page(
        '<details class="spoiler" style="color: rgb(255, 0, 0)" '
        'onclick="alert(1)"><summary title="evil" '
        'onmouseover="alert(2)">'
        "&lt;script&gt;alert(3)&lt;/script&gt;</summary>"
        "<p>&lt;b&gt;negrito&lt;/b&gt;</p></details>")
    assert ("<details><summary>&lt;script&gt;alert(3)"
            "&lt;/script&gt;</summary>"
            "<p>&lt;b&gt;negrito&lt;/b&gt;</p></details>") in html
    assert "onclick" not in html and "evil" not in html
    assert "<script>alert(3)</script>" not in html
    # A hand-built empty section renders nothing; junk
    # fields render only what the allowlist carries.
    node = Node(name="details-shelf")
    reader = Reader(node)
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._details_html(
        EpubDetails([], []), "work", state) == ""
    assert reader._details_html(
        EpubDetails("junk", None, is_open="yes"),
        "work", state) == ""


def test_reader_page_and_full_text_search_agree():
    node = Node(name="details-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Pergunta difícil.</p>"
            "<details><summary>Ver a resposta</summary>"
            "<p>A resposta é quarenta e dois.</p></details>"))]),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    html = Reader(node).read_page(record.work_id).decode()
    assert ("<details><summary>Ver a resposta</summary>"
            "<p>A resposta é quarenta e dois.</p></details>") in html
    # Search reads the plain text: the folded content is
    # findable, and the snippet shows label then content.
    report = node.search_full_text("quarenta")
    assert [hit.record.title for hit in report.hits] == ["Livro"]
    assert "Ver a resposta" in report.hits[0].snippet
    assert "quarenta e dois" in report.hits[0].snippet
