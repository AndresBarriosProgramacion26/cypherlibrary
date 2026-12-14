"""Reader on a phone, and at night.

The reader is what a non-technical person opens, often on a cheap
phone: without a viewport declaration a mobile browser renders the
page at desktop width and shrinks it, so the shelf and the book are
pinch-zoom work. And a reader whose system is in dark mode still got
the paper-white page at night. Every page now declares the viewport
and a light/dark color scheme, the stylesheet follows
``prefers-color-scheme`` for the reader's own chrome, narrow screens
get a full-width search box, and images never overflow the column.
No script is involved: the no-script CSP is unchanged.
"""

from cypherlibrary import Identity, Node
from cypherlibrary.reader import Reader


def _pages():
    node = Node(name="mobile-shelf")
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


def test_every_page_declares_viewport_and_color_scheme():
    for name, page in _pages().items():
        assert ('<meta name="viewport" '
                'content="width=device-width, initial-scale=1">') in page, name
        assert '<meta name="color-scheme" content="light dark">' in page, name


def test_stylesheet_follows_the_system_dark_mode():
    page = _pages()["home"]
    assert "@media (prefers-color-scheme:dark)" in page
    assert "color-scheme:dark" in page
    # The dark palette restyles the reader's own chrome, not just body.
    dark = page.split("@media (prefers-color-scheme:dark)", 1)[1]
    for selector in ("body{", "a{", ".meta{", "blockquote{",
                     "th{", "mark{", "code{", "input"):
        assert selector in dark, selector
    # The light palette is still the default.
    assert "background:#fdfcf8" in page


def test_narrow_screens_and_images_fit_the_column():
    page = _pages()["home"]
    assert "@media (max-width:40rem)" in page
    assert "input[type=search]{width:100%" in page
    assert "img{max-width:100%;height:auto}" in page
