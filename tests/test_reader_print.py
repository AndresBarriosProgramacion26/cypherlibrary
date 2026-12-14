"""Reader printing: the work on paper, not the browser chrome.

A reader who prints a chapter (for a class, a court file, a relative
without a screen) previously got the navigation, the search and
progress forms, and -- from a dark-mode system or a book passage set
in pale text on a dark wash -- light words the printer drops onto
white paper. The print stylesheet puts black on white, omits the
interactive chrome, and keeps headings with their text. No script.
"""

from cypherlibrary import Identity, Node
from cypherlibrary.reader import Reader


def _pages():
    node = Node(name="printing-shelf")
    curator = Identity.generate()
    record = node.add_work(
        b"Chapter one.\n", curator, title="A Book", author="An Author",
        language="en", license="Public domain", format="txt",
    )
    reader = Reader(node)
    return {
        "home": reader.home().decode(),
        "help": reader.help_page().decode(),
        "work": reader.work_page(record.work_id).decode(),
        "read": reader.read_page(record.work_id).decode(),
    }


def _print_block(page):
    assert "@media print{" in page
    # Print rules come after the dark-mode rules, so printing from a
    # dark system still yields a light page.
    assert page.index("@media print{") > page.index(
        "@media (prefers-color-scheme:dark)")
    return page.split("@media print{", 1)[1]


def test_every_page_prints_black_on_white_without_chrome():
    for name, page in _pages().items():
        block = _print_block(page)
        assert "color-scheme:light" in block, name
        assert "color:#000" in block and "background:#fff" in block, name
        # Book-stated pale text / dark washes cannot survive onto paper.
        assert "*{color:#000!important;background:transparent!important" in block, name
        # Navigation, skip link, search and progress forms stay off paper.
        assert "nav,.skip,form{display:none!important}" in block, name
        assert "@page{margin:2cm}" in page, name


def test_print_layout_keeps_text_together_and_fits_the_page():
    block = _print_block(_pages()["read"])
    assert "max-width:none" in block
    assert "figure,blockquote,tr{break-inside:avoid}" in block
    assert "h1,h2,h3,h4,h5,h6{break-after:avoid}" in block
    assert "orphans:3;widows:3" in block
    # A wide table scrolls on screen; on paper it must not be clipped
    # by that scrolling box.
    assert ".tablewrap{overflow:visible}" in block
    # Highlighting loses its wash on paper, so it gains an underline
    # instead of vanishing.
    assert "mark{text-decoration:underline}" in block


def test_help_page_says_how_printing_behaves():
    help_page = _pages()["help"]
    assert "Printing a page prints the work itself" in help_page
    assert "open a folded section first" in help_page
