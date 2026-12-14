"""EPUB CSS ``list-style`` shorthand: the marker
style and position stated together. The reader
now expands the shorthand to the
``list-style-type`` and ``list-style-position``
longhands it resets together, in declaration
order, inline and in stylesheet rules alike:
components in any order, an omitted type
stating ``disc`` and an omitted position
stating ``outside`` (the initial values, a
stated ``initial`` stating that same pair),
and a ``none`` setting whichever of the type
and the image is not otherwise stated, as CSS
states it. Only the allowlisted marker word
and position keyword survive — an image other
than ``none`` (a ``url()`` never fetched or
emitted), a marker style outside the allowlist,
a component twice, ``inherit``/``unset``/
``revert``, quoted or functional values, and a
hostile value state nothing while the words
beside them still show, and no CSS text
reaches the page. Both longhands inherit, so a
value stated on a container or list is carried
to the words inside it until a nearer element
states its own; the carried position rides on
the run's span, so it may not move the rebuilt
marker in the current layout, and no marker is
invented."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.reader import Reader, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

INSIDE = frozenset({"list-style-position:inside"})


def styles(book):
    return [(str(block), block.list_kind, block.list_style)
            for block in book.chapters[0].blocks]


def test_inline_components_any_order_and_none():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<ul style="list-style: square inside">'
        "<li>um</li></ul>"
        '<ol style="list-style: INSIDE lower-roman">'
        "<li>dois</li></ol>"
        '<ul style="list-style: none"><li>três</li></ul>'
        '<ul style="list-style: none inside">'
        "<li>quatro</li></ul>"
        # A ``none`` beside a stated type is the
        # image component, whichever side it sits
        # on; twice it is the type and the image
        # both, and beside a type and a position
        # it completes the three components.
        '<ul style="list-style: disc none">'
        "<li>cinco</li></ul>"
        '<ul style="list-style: none circle">'
        "<li>seis</li></ul>"
        '<ul style="list-style: none none inside">'
        "<li>sete</li></ul>"
        '<ul style="list-style: square outside none">'
        "<li>oito</li></ul>",
    ))]))
    blocks = book.chapters[0].blocks
    assert styles(book) == [
        ("um", "ul", "square"),
        ("dois", "ol", "lower-roman"),
        ("três", "ul", "none"),
        ("quatro", "ul", "none"),
        ("cinco", "ul", "disc"),
        ("seis", "ul", "circle"),
        ("sete", "ul", "none"),
        ("oito", "ul", "square"),
    ]
    # The position component rides the items'
    # words only where the shorthand states
    # ``inside``; the omitted or ``outside``
    # position is the initial value and rides
    # unstated.
    assert [shapes(block) for block in blocks] == [
        [("EpubEmphasis", "um", INSIDE)],
        [("EpubEmphasis", "dois", INSIDE)],
        [("str", "três", frozenset())],
        [("EpubEmphasis", "quatro", INSIDE)],
        [("str", "cinco", frozenset())],
        [("str", "seis", frozenset())],
        [("EpubEmphasis", "sete", INSIDE)],
        [("str", "oito", frozenset())],
    ]


def test_declaration_order_against_longhands():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        # A later longhand overrides the
        # shorthand's component beside it, and
        # only that component.
        '<ul style="list-style: square inside; '
        'list-style-type: disc"><li>um</li></ul>'
        '<ul style="list-style: square inside; '
        'list-style-position: outside">'
        "<li>dois</li></ul>"
        # A later shorthand overrides both
        # earlier longhands, resetting the
        # position it does not name.
        '<ul style="list-style-type: disc; '
        'list-style-position: inside; '
        'list-style: square"><li>três</li></ul>'
        # An ``!important`` shorthand beats a
        # later normal longhand; an
        # ``!important`` longhand beats the
        # shorthand's component beside it.
        '<ul style="list-style: square inside '
        '!important; list-style-type: disc; '
        'list-style-position: outside">'
        "<li>quatro</li></ul>"
        '<ul style="list-style: square inside; '
        'list-style-type: disc !important">'
        "<li>cinco</li></ul>",
    ))]))
    blocks = book.chapters[0].blocks
    assert [block.list_style for block in blocks] == [
        "disc", "square", "square", "square", "disc"]
    assert [shapes(block) for block in blocks] == [
        [("EpubEmphasis", "um", INSIDE)],
        [("str", "dois", frozenset())],
        [("str", "três", frozenset())],
        [("EpubEmphasis", "quatro", INSIDE)],
        [("EpubEmphasis", "cinco", INSIDE)],
    ]


def test_stylesheet_cascade_containers_links_cells():
    book = linked(
        '<div class="sq"><p>Texto um.</p></div>'
        '<p>Texto <a class="sq" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="sq"><tr><td>célula um</td>'
        '<td><span class="lo">célula dois</span>'
        "</td></tr></table>"
        '<ul class="sq"><li>item um</li>'
        '<li class="lo">item dois</li></ul>'
        '<ul class="ordem"><li>item três</li></ul>'
        '<ul class="imp" style="list-style: disc">'
        "<li>item quatro</li></ul>"
        '<ul class="sq" style="list-style: disc '
        'outside !important"><li>item cinco</li></ul>',
        ".sq { list-style: square inside; }"
        ".lo { list-style: circle; }"
        # Declaration order inside one rule
        # block: the later longhand overrides
        # the shorthand's type, the position
        # beside it standing.
        ".ordem { list-style: square inside; "
        "list-style-type: lower-alpha; }"
        ".imp { list-style: square inside "
        "!important; }")
    block, linked_block, row, first, second, third, \
        fourth, fifth = book.chapters[0].blocks
    # Stated on the container, the shorthand's
    # position is inherited by the prose, the
    # link, and the cells inside it; a nearer
    # shorthand naming no position resets it
    # back to ``outside``, riding unstated.
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", INSIDE)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", INSIDE)]
    first_cell, second_cell = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first_cell.segments] == [
        ("EpubEmphasis", "célula um", INSIDE)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second_cell.segments] == [
        ("str", "célula dois", frozenset())]
    # On the list, both components land: the
    # marker style on the items, the position
    # on their words; an item's own shorthand
    # replaces both.
    assert (first.list_style, shapes(first)) == (
        "square", [("EpubEmphasis", "item um", INSIDE)])
    assert (second.list_style, shapes(second)) == (
        "circle", [("str", "item dois", frozenset())])
    assert (third.list_style, shapes(third)) == (
        "lower-alpha",
        [("EpubEmphasis", "item três", INSIDE)])
    # A stylesheet ``!important`` shorthand
    # beats a normal inline shorthand; an
    # inline ``!important`` shorthand beats a
    # normal rule, per longhand.
    assert (fourth.list_style, shapes(fourth)) == (
        "square",
        [("EpubEmphasis", "item quatro", INSIDE)])
    assert (fifth.list_style, shapes(fifth)) == (
        "disc", [("str", "item cinco", frozenset())])


def test_omitted_components_reset_and_inherit():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<ul style="list-style: square inside">'
        "<li>externo um"
        # The nested shorthand names only a
        # position, so its type resets to the
        # initial ``disc`` instead of inheriting
        # the enclosing ``square``.
        '<ul style="list-style: inside">'
        "<li>interno um</li></ul></li>"
        # An item shorthand naming only a type
        # resets the inherited position back to
        # ``outside``.
        '<li style="list-style: circle">'
        "externo dois</li>"
        # ``inherit``/``unset`` as the whole
        # shorthand state nothing: the enclosing
        # style and position stand.
        '<li style="list-style: inherit">'
        "externo três</li>"
        '<li style="list-style: unset">'
        "externo quatro</li></ul>"
        # ``initial`` states the initial pair,
        # and a position-only shorthand on an
        # ordered list resets its marker to
        # ``disc``, beating the ``type`` hint.
        '<ol type="a" style="list-style: inside">'
        "<li>numerado um</li></ol>"
        '<ol style="list-style: initial">'
        "<li>numerado dois</li></ol>"
        '<ol style="list-style-type: initial">'
        "<li>numerado três</li></ol>",
    ))]))
    blocks = book.chapters[0].blocks
    assert styles(book) == [
        ("externo um", "ul", "square"),
        ("interno um", "ul", "disc"),
        ("externo dois", "ul", "circle"),
        ("externo três", "ul", "square"),
        ("externo quatro", "ul", "square"),
        ("numerado um", "ol", "disc"),
        ("numerado dois", "ol", "disc"),
        ("numerado três", "ol", "disc"),
    ]
    assert [shapes(block) for block in blocks] == [
        [("EpubEmphasis", "externo um", INSIDE)],
        [("EpubEmphasis", "interno um", INSIDE)],
        [("str", "externo dois", frozenset())],
        [("EpubEmphasis", "externo três", INSIDE)],
        [("EpubEmphasis", "externo quatro", INSIDE)],
        [("EpubEmphasis", "numerado um", INSIDE)],
        [("str", "numerado dois", frozenset())],
        [("str", "numerado três", frozenset())],
    ]


def test_unread_and_hostile_shorthands_state_nothing():
    book = linked(
        '<p class="li">a <span style="list-style: '
        'url(https://example.invalid/x) square '
        'inside">1</span> '
        'b <span style="list-style: square '
        'url(marker.png)">2</span> '
        'c <span style="list-style: var(--evil)">3</span> '
        'd <span style="list-style: square circle">'
        "4</span> "
        'e <span style="list-style: inside outside">'
        "5</span> "
        'f <span style="list-style: lower-greek '
        'inside">6</span> '
        "g <span style=\"list-style: '•' inside\">"
        "7</span> "
        'h <span style="list-style: disc none none">'
        "8</span> "
        'i <span style="-moz-list-style: square '
        'inside">9</span> '
        'j <span style="list-style: revert">10</span> '
        'k <span style="list-style: square inside; '
        'list-style: url(evil)">11</span> fim.</p>'
        '<ul style="list-style: url(evil) inside">'
        "<li>item um</li></ul>",
        ".li { list-style-position: inside; }")
    block, item = book.chapters[0].blocks
    # An image other than ``none``, a functional
    # or quoted value, a component twice or
    # beside its pair, a marker style outside
    # the allowlist, a third ``none``, a
    # vendor-prefixed spelling, and ``revert``
    # state nothing at all: the inherited
    # position stands through every one, and a
    # valid shorthand beside a later unread one
    # keeps its stated position (11).
    assert shapes(block) == [
        ("EpubEmphasis", str(block), INSIDE)]
    # The unread shorthand on the list states
    # neither component: no marker style is
    # invented and no position is carried.
    assert item.list_style == ""
    assert shapes(item) == [("str", "item um", frozenset())]
    html = _segments_html(block.segments)
    assert "url(" not in html and "var(" not in html
    assert "example.invalid" not in html
    assert "marker.png" not in html
    assert "-moz" not in html and "lower-greek" not in html


def test_html_fallback_and_reader_rendering():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.sq { list-style: square inside; }"
            "</style></head><body>"
            '<ul class="sq"><li>item um'
            '<li style="list-style: circle">item dois'
            "</ul>"
            '<ol style="list-style: inside '
            'lower-roman"><li>numerado um</ol>'
            '<p>Um <span style="list-style: none '
            'inside">dois</span> fim</p>'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    first, second, numbered, prose = (
        book.chapters[0].blocks)
    assert (first.list_style, shapes(first)) == (
        "square", [("EpubEmphasis", "item um", INSIDE)])
    # The item's own shorthand replaces the
    # list's style and resets its position.
    assert (second.list_style, shapes(second)) == (
        "circle", [("str", "item dois", frozenset())])
    assert (numbered.list_kind, numbered.list_style,
            shapes(numbered)) == (
        "ol", "lower-roman",
        [("EpubEmphasis", "numerado um", INSIDE)])
    assert [shape for shape in shapes(prose)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", INSIDE)]
    # The reader needs no new entry format: the
    # marker style and the position show as the
    # same fixed declarations the longhands
    # already produced.
    node = Node(name="list-style-shorthand-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<ul style="list-style: square inside">'
            "<li>Quadrado</li></ul>"))]),
        Identity.generate(), title="Livro de Teste",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('<li style="list-style-type:square">'
            '<span style="list-style-position:inside">'
            "Quadrado</span></li>") in page


def test_shorthand_beside_other_declarations():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<ul style="color: red; list-style: '
        'decimal-leading-zero inside; '
        'background: url(https://example.invalid/x)">'
        "<li>um</li></ul>"
        # A shorthand value the book cases
        # freely, with the importance marker
        # cased too, still states its pair.
        '<ul style="LIST-STYLE: Square Inside '
        '!IMPORTANT"><li>dois</li></ul>',
    ))]))
    first, second = book.chapters[0].blocks
    assert (first.list_style, shapes(first)) == (
        "decimal-leading-zero",
        [("EpubEmphasis", "um",
          INSIDE | {"text-color:red"})])
    assert (second.list_style, shapes(second)) == (
        "square", [("EpubEmphasis", "dois", INSIDE)])
    html = _segments_html(first.segments)
    assert "url(" not in html
    assert "example.invalid" not in html
