"""EPUB tables in the reader: rows keep their cells.

A table used to flatten into one paragraph per row, losing which
words were headers, which column an empty cell held open, and
where one cell ended. Now a row is a ``tr`` block carrying its
cells (header flag, segments, bounded colspan/rowspan), its plain text is the cells joined
with ``" | "`` for search, and the reader renders consecutive
rows as one table. ``colspan``/``rowspan`` keep merged cells merged as bounded
integers (grid capped, nonsense reads as one); CSS is not read. A nested table
flattens into the cell that holds it, and an image inside a cell
follows its row in the flow instead of breaking the grid.
"""

import base64

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import MAX_CELLS_PER_ROW, EpubImage
from cypherlibrary.reader import Reader
import cypherlibrary.reader as reader_module

from tests.test_epub_text import chapter, make_book

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

TABLE = make_book([("c1", "cap1.xhtml", chapter(
    "Capítulo",
    "<h1>Capítulo</h1>"
    "<table><caption>Edições guardadas</caption>"
    "<thead><tr><th>Ano</th><th>Cidade</th><th>Obra</th></tr></thead>"
    "<tbody>"
    '<tr><td>1900</td><td></td><td colspan="2">Primeira</td></tr>'
    "<tr><td></td><td></td><td></td></tr>"
    "<tr><td>1950</td><td><p>Porto</p><ul><li>Alto</li></ul></td>"
    "<td>Segunda</td></tr>"
    "</tbody></table><p>Fim.</p>",
))])


def blocks(book):
    return book.chapters[0].blocks


def rows(book):
    return [block for block in blocks(book)
            if getattr(block, "kind", "") == "tr"]


def page(data):
    node = Node(name="table-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro de Teste",
        format="epub", license="Public domain")
    return Reader(node).read_page(record.work_id).decode()


def test_xhtml_table_rows_keep_their_cells():
    book = extract_epub_text(TABLE)
    assert [(getattr(block, "kind", "image"), str(block))
            for block in blocks(book)] == [
        ("p", "Edições guardadas"),  # caption stays a paragraph
        ("tr", "Ano | Cidade | Obra"),
        ("tr", "1900 |  | Primeira"),  # empty cell keeps its column
        # The all-empty row is dropped; blocks inside a cell
        # flatten into it.
        ("tr", "1950 | Porto Alto | Segunda"),
        ("p", "Fim."),
    ]
    header, first, _ = rows(book)
    assert [cell.header for cell in header.cells] == [True, True, True]
    assert [cell.header for cell in first.cells] == [False] * 3
    assert [cell.text for cell in first.cells] == ["1900", "", "Primeira"]
    # The merged cell keeps its span, as a bounded integer.
    assert len(first.cells) == 3
    assert [cell.colspan for cell in first.cells] == [1, 1, 2]
    assert [cell.rowspan for cell in first.cells] == [1, 1, 1]
    # Plain text for search is the joined row.
    assert "1900 |  | Primeira" in book.chapters[0].paragraphs


def test_link_in_cell_is_vetted_like_any_link():
    data = make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            "<h1>Um</h1><table><tr>"
            '<td><a href="cap2.xhtml">ver nota</a></td>'
            '<td><a href="https://example.invalid/x">fora</a></td>'
            "</tr></table>")),
        ("c2", "cap2.xhtml", chapter(
            "Dois", "<h1>Dois</h1><p>Nota.</p>")),
    ])
    book = extract_epub_text(data)
    row = rows(book)[0]
    internal = row.cells[0].segments[0]
    external = row.cells[1].segments[0]
    assert internal.chapter == 1 and internal.href == ""
    assert external.chapter is None and external.href == ""
    rendered = page(data)
    assert '<td><a href="#chapter-1">ver nota</a></td>' in rendered
    assert "<td>fora</td>" in rendered
    assert "example.invalid" not in rendered


def test_hostile_cell_markup_is_escaped_in_reader():
    data = make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<h1>Capítulo</h1><table><tr>"
        '<td onclick="alert(1)">&lt;script&gt;alert(2)&lt;/script&gt;</td>'
        "<td>ok</td></tr></table>",
    ))])
    rendered = page(data)
    assert "<td>&lt;script&gt;alert(2)&lt;/script&gt;</td>" in rendered
    assert "<script>alert" not in rendered
    assert "onclick" not in rendered


def test_html_fallback_unclosed_cells_and_rows():
    # Sloppy HTML: unclosed cells, rows, and table, bare ampersand.
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<h1>Capítulo</h1>"
            "<table><caption>Edições</caption>"
            "<tr><th>Ano<th>Obra"
            "<tr><td>1900<td>Primeira"
            "<tr><td>1950<td><td>Extra"
            "</table><p>Fim & fim</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert [(getattr(block, "kind", "image"), str(block))
            for block in blocks(book)] == [
        ("p", "Edições"),
        ("tr", "Ano | Obra"),
        ("tr", "1900 | Primeira"),
        ("tr", "1950 |  | Extra"),
        ("p", "Fim & fim"),
    ]
    assert [cell.header for cell in rows(book)[0].cells] == [True, True]


def test_nested_table_flattens_into_the_outer_cell():
    body = (
        "<h1>Capítulo</h1><table>"
        "<tr><th>Fora</th><th>Detalhe</th></tr>"
        "<tr><td>antes</td><td><table>"
        "<tr><td>a</td><td>b</td></tr>"
        "<tr><td>c</td><td></td></tr>"
        "</table></td></tr>"
        "<tr><td>depois</td><td>fim</td></tr></table>"
    )
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    # The inner rows never become outer rows or columns.
    assert [str(row) for row in rows(book)] == [
        "Fora | Detalhe",
        "antes | a | b; c |",
        "depois | fim",
    ]
    assert len(rows(book)[1].cells) == 2

    html = ("<html><head><title>Capítulo</title></head><body>"
            "<h1>Capítulo</h1><table>"
            "<tr><td>antes<td><table>"
            "<tr><td>a<td>b<tr><td>c<td>"
            "</table><td>depois</table>"
            "<p>Fim & fim</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert [str(row) for row in rows(book)] == [
        "antes | a | b; c | | depois"]
    assert len(rows(book)[0].cells) == 3


def test_row_cell_cap_merges_excess_without_losing_words():
    cells = "".join(f"<td>c{index}</td>" for index in range(70))
    data = make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        f"<h1>Capítulo</h1><table><tr>{cells}</tr></table>"))])
    row = rows(extract_epub_text(data))[0]
    assert len(row.cells) == MAX_CELLS_PER_ROW
    assert row.cells[-1].text == " | ".join(
        f"c{index}" for index in range(MAX_CELLS_PER_ROW - 1, 70))
    assert all(f"c{index}" in str(row) for index in range(70))


def test_image_in_cell_follows_its_row():
    data = make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<h1>Capítulo</h1><table>"
            '<tr><td>antes</td><td><img src="mapa.png" '
            'alt="Mapa"/></td></tr>'
            "<tr><td>depois</td><td>fim</td></tr></table>"))],
        manifest_extra='<item id="mapa" href="mapa.png" '
                       'media-type="image/png"/>',
        files_extra={"OEBPS/mapa.png": PNG},
    )
    book = extract_epub_text(data)
    flow = blocks(book)
    assert [getattr(block, "kind", "image") for block in flow] == [
        "tr", "image", "tr"]
    assert isinstance(flow[1], EpubImage) and flow[1].alt == "Mapa"
    assert str(flow[0]) == "antes | "
    rendered = page(data)
    # The figure sits between the two halves of the table, and
    # both halves are closed tables.
    assert rendered.count("<table>") == 2
    assert rendered.count("</table></div>") == 2
    assert rendered.index("</table></div>") < rendered.index("<figure>")


def test_reader_groups_consecutive_rows_into_one_table():
    rendered = page(TABLE)
    assert rendered.count("<table>") == 1
    assert (
        '<div class="tablewrap"><table>'
        "<tr><th>Ano</th><th>Cidade</th><th>Obra</th></tr>"
        "<tr><td>1900</td><td></td>"
        '<td colspan="2">Primeira</td></tr>'
        "<tr><td>1950</td><td>Porto Alto</td><td>Segunda</td></tr>"
        "</table></div><p>Fim.</p>"
    ) in rendered
    assert "<p>Edições guardadas</p>" in rendered
    # Wide tables scroll sideways instead of breaking the page.
    assert ".tablewrap{overflow-x:auto" in rendered


def test_reader_budget_cut_never_leaves_a_table_open(monkeypatch):
    first = "Ano | Cidade | Obra"
    monkeypatch.setattr(
        reader_module, "MAX_READ_CHARS", len("Edições guardadas")
        + len(first) + 5)
    rendered = page(TABLE)
    assert rendered.count("<table>") == 1
    assert rendered.count("</table></div>") == 1
    # The row the budget cuts reads as escaped plain text.
    assert "<p>1900 </p>" in rendered
    assert "Shown in part" in rendered


def test_spans_in_xhtml_and_html_fallback():
    data = make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<table>"
        '<tr><th colspan="2">Anos</th><th rowspan="2">Obra</th></tr>'
        "<tr><td>1900</td><td>1950</td></tr>"
        "</table>"))])
    header, _ = rows(extract_epub_text(data))
    assert [(c.colspan, c.rowspan) for c in header.cells] == [
        (2, 1), (1, 2)]
    rendered = page(data)
    assert '<th colspan="2">Anos</th>' in rendered
    assert '<th rowspan="2">Obra</th>' in rendered

    html = ("<html><head><title>Capítulo</title></head><body>"
            '<table><tr><td colspan="3">largo'
            '<td rowspan="2">alto'
            "<tr><td>a<td>b<td>c</table></body></html>")
    data = make_book([("c1", "cap1.xhtml", html)])
    first, _ = rows(extract_epub_text(data))
    assert [(c.colspan, c.rowspan) for c in first.cells] == [
        (3, 1), (1, 2)]


def test_hostile_spans_are_bounded_integers():
    data = make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<table><tr>"
        '<td colspan="99999999999999999999">enorme</td>'
        '<td rowspan="99999">alto</td>'
        '<td colspan="0">zero</td>'
        '<td colspan="-2">negativo</td>'
        '<td colspan="2.5">fração</td>'
        '<td colspan="x&quot; onclick=&quot;evil()">texto</td>'
        "</tr></table>"))])
    row = rows(extract_epub_text(data))[0]
    # The grid is at most MAX_CELLS_PER_ROW columns wide, every
    # cell keeps its own column, and nonsense reads as one.
    assert sum(cell.colspan for cell in row.cells) <= MAX_CELLS_PER_ROW
    assert [cell.colspan for cell in row.cells[2:]] == [1, 1, 1, 1]
    assert row.cells[1].rowspan == 1000
    rendered = page(data)
    assert "onclick" not in rendered
    assert 'rowspan="1000"' in rendered


def test_grid_cap_reserves_a_column_per_cell():
    cells = "".join(
        f'<td colspan="64">c{index}</td>' for index in range(4))
    data = make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo", f"<table><tr>{cells}</tr></table>"))])
    row = rows(extract_epub_text(data))[0]
    assert [cell.colspan for cell in row.cells] == [61, 1, 1, 1]
    assert sum(cell.colspan for cell in row.cells) == MAX_CELLS_PER_ROW
