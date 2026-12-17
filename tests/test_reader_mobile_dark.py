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
    # The dark palette is a set of chrome variables the system
    # theme selects under a dark system; every chrome rule reads
    # the variables, so links, meta, quotes, tables, marks, code,
    # and fields all follow, not just body.
    dark = page.split("@media (prefers-color-scheme:dark)", 1)[1]
    assert "body.theme-system{" in dark
    for variable in ("--ink:#e9f0e6", "--paper:#081a12",
                     "--link:#e6cd8f", "--muted:#b8c9b4",
                     "--wash:#123528", "--mark-bg:#6b5518"):
        assert variable in dark, variable
    assert "body.theme-system input" in dark
    for rule in ("a{color:var(--link)}", ".meta{color:var(--muted)",
                 "th{background:var(--wash)}",
                 "mark{background:var(--mark-bg)"):
        assert rule in page, rule
    # An explicit choice overrides the system either way.
    assert "body.theme-dark{" in page
    assert "body.theme-light{color-scheme:light}" in page
    # The light palette is still the default.
    assert "--paper:#f6f4ea" in page


def test_narrow_screens_and_images_fit_the_column():
    page = _pages()["home"]
    assert "@media (max-width:40rem)" in page
    assert ".search-row{flex-direction:column}" in page
    assert "img{max-width:100%;height:auto}" in page
