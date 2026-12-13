"""PDF internal links and document outline in the reader.

The safety property mirrors the EPUB reader's internal links: a
link or bookmark survives vetting only as the number of a page in
this book's own page tree. URI/Launch/RemoteGoTo/JavaScript
actions are never clickable and their target strings never reach
the extracted data or the reader page; outline titles are the
book's own words, escaped like catalog metadata; hostile link and
outline trees are bounded and loop-safe.
"""

from cypherlibrary import Identity, Node, extract_pdf_text
from cypherlibrary import pdf_text
from cypherlibrary.reader import Reader


def make_pdf(objects, root=1):
    out = [b"%PDF-1.7\n"]
    for number in sorted(objects):
        value = objects[number]
        out.append(b"%d 0 obj\n" % number)
        if isinstance(value, tuple):
            dictionary, stream = value
            out.append(dictionary + b"\nstream\n" + stream + b"\nendstream\n")
        else:
            out.append(value + b"\n")
        out.append(b"endobj\n")
    out.append(b"trailer\n<< /Root %d 0 R >>\n%%%%EOF\n" % root)
    return b"".join(out)


def page_ref(number):
    """Object number of 1-based page ``number`` in ``book``."""
    return 10 + (number - 1) * 2


def book(pages=3, annots=None, catalog_extra=b"", extra=None):
    """A book whose pages show "Text of page N". ``annots`` maps a
    1-based page number to the raw ``/Annots`` value bytes."""
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R " + catalog_extra + b" >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    kids = []
    for number in range(1, pages + 1):
        page_obj, content_obj = page_ref(number), page_ref(number) + 1
        kids.append(b"%d 0 R" % page_obj)
        annot = b""
        if annots and number in annots:
            annot = b" /Annots " + annots[number]
        objects[page_obj] = (
            b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R >> >>%s >>"
            % (content_obj, annot))
        content = b"BT /F1 12 Tf (Text of page %d) Tj ET" % number
        objects[content_obj] = (b"<< /Length %d >>" % len(content), content)
    objects[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(kids), pages)
    objects.update(extra or {})
    return make_pdf(objects)


def link_annots(*bodies):
    """Annotation objects 20, 21, … and the /Annots value naming
    them, for ``book(annots={1: value}, extra=objects)``."""
    objects = {20 + index: body for index, body in enumerate(bodies)}
    value = b"[%s]" % b" ".join(
        b"%d 0 R" % number for number in sorted(objects))
    return value, objects


def test_dest_goto_integer_named_and_indirect_links():
    annots, objects = link_annots(
        # Explicit destination array.
        b"<< /Type /Annot /Subtype /Link /Rect [0 0 10 10] "
        b"/Dest [%d 0 R /XYZ 0 700 null] >>" % page_ref(4),
        # GoTo action.
        b"<< /Subtype /Link /A << /S /GoTo /D [%d 0 R /Fit] >> >>"
        % page_ref(2),
        # Integer page-number destination (0-based in the file).
        b"<< /Subtype /Link /Dest [2 /Fit] >>",
        # Named destination, through the catalog name tree.
        b"<< /Subtype /Link /Dest (start) >>",
        # Destination behind a reference; duplicate of the GoTo
        # target, so listed once.
        b"<< /Subtype /Link /Dest 30 0 R >>",
    )
    objects[30] = b"[%d 0 R /FitH 700]" % page_ref(2)
    # The name tree's leaf lives in its own object, under /Kids.
    objects[31] = (
        b"<< /Names [(start) [%d 0 R /Fit] "
        b"(wrapped) << /D [%d 0 R /Fit] >>] >>"
        % (page_ref(1), page_ref(3)))
    pdf = book(
        pages=4, annots={1: annots}, extra=objects,
        catalog_extra=b"/Names << /Dests << /Kids [31 0 R] >> >>")
    text = extract_pdf_text(pdf)
    assert [link.target_page for link in text.pages[0].links] == [4, 2, 3, 1]
    assert text.pages[1].links == []


def test_legacy_dests_dictionary_named_link():
    annots, objects = link_annots(
        b"<< /Subtype /Link /Dest /chapter-two >>",
        b"<< /Subtype /Link /A << /S /GoTo /D (wrapped) >> >>",
    )
    pdf = book(
        annots={1: annots}, extra=objects,
        catalog_extra=(
            b"/Dests << /chapter-two [%d 0 R /Fit] >> "
            b"/Names << /Dests << /Names "
            b"[(wrapped) << /D [%d 0 R /Fit] >>] >> >>"
            % (page_ref(2), page_ref(3))))
    text = extract_pdf_text(pdf)
    assert [link.target_page for link in text.pages[0].links] == [2, 3]


EVIL = b"https://evil.example/steal?x=1"


def test_external_actions_are_dropped_target_and_all():
    annots, objects = link_annots(
        b"<< /Subtype /Link /A << /S /URI /URI (%s) >> >>" % EVIL,
        b"<< /Subtype /Link /A << /S /Launch /F (evil.exe) >> >>",
        b"<< /Subtype /Link /A << /S /RemoteGoTo /F (other.pdf) "
        b"/D [0 /Fit] >> >>",
        b"<< /Subtype /Link /A << /S /GoToR /F (other.pdf) "
        b"/D [0 /Fit] >> >>",
        b"<< /Subtype /Link /A << /S /JavaScript /JS (app.alert(1)) >> >>",
        b"<< /Subtype /Link /A << /S /Named /N /NextPage >> >>",
        # Not a link annotation at all, destination notwithstanding.
        b"<< /Subtype /Text /Contents (note) /Dest [%d 0 R /Fit] >>"
        % page_ref(2),
        # A bad /Dest is judged alone; the GoTo behind it is not
        # a fallback.
        b"<< /Subtype /Link /Dest (missing) "
        b"/A << /S /GoTo /D [%d 0 R /Fit] >> >>" % page_ref(2),
    )
    text = extract_pdf_text(book(annots={1: annots}, extra=objects))
    assert text.pages[0].links == []
    # The targets are not merely unclickable: they are absent
    # from everything extraction kept.
    kept = repr(text)
    assert "evil" not in kept and "other.pdf" not in kept
    assert "app.alert" not in kept


def test_destinations_outside_the_page_tree_are_ignored():
    annots, objects = link_annots(
        b"<< /Subtype /Link /Dest [3 0 R /Fit] >>",       # the font
        b"<< /Subtype /Link /Dest [99 0 R /Fit] >>",      # no such page
        b"<< /Subtype /Link /Dest [99 /Fit] >>",          # past the end
        b"<< /Subtype /Link /Dest [-1 /Fit] >>",          # before it
        b"<< /Subtype /Link /Dest [%d 0 R /Bogus] >>" % page_ref(2),
        b"<< /Subtype /Link /Dest (loop) >>",             # names itself
        b"<< /Subtype /Link /Dest [%d 0 R /Fit] >>" % page_ref(2),
    )
    pdf = book(
        annots={1: annots}, extra=objects,
        catalog_extra=(
            b"/Names << /Dests << /Names [(loop) (loop)] >> >>"))
    text = extract_pdf_text(pdf)
    assert [link.target_page for link in text.pages[0].links] == [2]


def test_malformed_annotations_are_skipped_rest_reads():
    inline = (
        b"[<< /Subtype /Link /Dest [%d 0 R /Fit] >> 999 0 R (junk) "
        b"<< /Subtype /Link >>]" % page_ref(3))
    text = extract_pdf_text(book(annots={1: inline, 2: b"/NotAnArray"}))
    assert [link.target_page for link in text.pages[0].links] == [3]
    assert text.pages[1].links == []
    assert text.pages[0].lines == ["Text of page 1"]


def outline_book():
    utf16_title = "Seção <script>alert(1)</script>"
    hex_title = b"<FEFF" + utf16_title.encode("utf-16-be").hex().encode() + b">"
    objects = {
        40: b"<< /Type /Outlines /First 41 0 R /Last 43 0 R /Count 3 >>",
        # PDFDocEncoding: \355 is í, \200 is a bullet.
        41: b"<< /Title (Cap\\355tulo \\200 Um) /Parent 40 0 R "
            b"/Dest [%d 0 R /Fit] /First 42 0 R /Next 43 0 R >>"
            % page_ref(1),
        42: b"<< /Title " + hex_title + b" /Parent 41 0 R "
            b"/A << /S /GoTo /D [%d 0 R /Fit] >> >>" % page_ref(2),
        43: b"<< /Title (Fim) /Parent 40 0 R /Dest (end) >>",
    }
    return book(
        catalog_extra=(
            b"/Outlines 40 0 R "
            b"/Names << /Dests << /Names [(end) [%d 0 R /Fit]] >> >>"
            % page_ref(3)),
        extra=objects)


def test_outline_nested_titles_and_destinations():
    text = extract_pdf_text(outline_book())
    assert [(entry.title, entry.page, entry.depth)
            for entry in text.outline] == [
        ("Capítulo • Um", 1, 0),
        ("Seção <script>alert(1)</script>", 2, 1),
        ("Fim", 3, 0),
    ]


def test_outline_loops_and_unvetted_entries_are_bounded():
    objects = {
        40: b"<< /Type /Outlines /First 41 0 R >>",
        # Child points at itself; sibling chain loops back.
        41: b"<< /Title (A) /Dest [%d 0 R /Fit] "
            b"/First 41 0 R /Next 42 0 R >>" % page_ref(1),
        # External action: dropped, but its sibling still reads.
        42: b"<< /Title (B) /A << /S /URI /URI (%s) >> "
            b"/Next 43 0 R >>" % EVIL,
        43: b"<< /Title (C) /Dest [99 0 R /Fit] /Next 44 0 R >>",
        44: b"<< /Title (D) /Dest [%d 0 R /Fit] /Next 41 0 R >>"
            % page_ref(2),
    }
    text = extract_pdf_text(book(
        catalog_extra=b"/Outlines 40 0 R", extra=objects))
    assert [(entry.title, entry.page) for entry in text.outline] == [
        ("A", 1), ("D", 2)]
    assert "evil" not in repr(text.outline)


def test_link_and_outline_caps(monkeypatch):
    annots, objects = link_annots(*[
        b"<< /Subtype /Link /Dest [%d 0 R /Fit] >>" % page_ref(number)
        for number in (1, 2, 3)])
    monkeypatch.setattr(pdf_text, "MAX_LINKS", 2)
    text = extract_pdf_text(book(annots={1: annots}, extra=objects))
    assert [link.target_page for link in text.pages[0].links] == [1, 2]
    assert text.truncated

    monkeypatch.setattr(pdf_text, "MAX_OUTLINE_ENTRIES", 1)
    text = extract_pdf_text(outline_book())
    assert len(text.outline) == 1 and text.truncated

    monkeypatch.setattr(pdf_text, "MAX_ANNOTATIONS_PER_PAGE", 1)
    text = extract_pdf_text(book(annots={1: annots}, extra=objects))
    assert [link.target_page for link in text.pages[0].links] == [1]
    assert text.truncated


def test_outline_depth_and_title_caps(monkeypatch):
    objects = {40: b"<< /Type /Outlines /First 41 0 R >>"}
    for depth in range(5):
        number = 41 + depth
        child = b" /First %d 0 R" % (number + 1) if depth < 4 else b""
        objects[number] = (
            b"<< /Title (%s) /Dest [%d 0 R /Fit]%s >>"
            % (b"X" * 600 if depth == 0 else b"deep",
               page_ref(1), child))
    monkeypatch.setattr(pdf_text, "MAX_OUTLINE_DEPTH", 2)
    text = extract_pdf_text(book(
        catalog_extra=b"/Outlines 40 0 R", extra=objects))
    assert [entry.depth for entry in text.outline] == [0, 1, 2]
    assert len(text.outline[0].title) == pdf_text.MAX_OUTLINE_TITLE
    assert text.truncated


def _shelf_with(data):
    node = Node(name="shelf")
    identity = Identity.generate()
    record = node.add_work(data, identity, title="Livro",
                           author="Autora", format="pdf",
                           license="public domain")
    return node, record


def test_reader_contents_page_anchors_and_links():
    annots, objects = link_annots(
        b"<< /Subtype /Link /Dest [%d 0 R /Fit] >>" % page_ref(2),
        b"<< /Subtype /Link /A << /S /URI /URI (%s) >> >>" % EVIL,
    )
    # The outline book plus an internal and an external link on
    # page 1, rebuilt through the same builder shapes.
    pdf = outline_book()
    node, record = _shelf_with(pdf)
    page = Reader(node).read_page(record.work_id).decode()
    assert "<h2>Contents</h2>" in page
    assert '<a href="#page-1">Capítulo • Um</a>' in page
    assert 'id="page-2"' in page
    # Hostile outline title escaped, never markup.
    assert "Seção &lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script>alert" not in page

    node, record = _shelf_with(book(annots={1: annots}, extra=objects))
    page = Reader(node).read_page(record.work_id).decode()
    assert 'Links on this page: <a href="#page-2">page 2</a>.' in page
    assert 'id="page-2"' in page
    # The external target is absent, not merely unclickable.
    assert "evil.example" not in page
    assert 'href="http' not in page
