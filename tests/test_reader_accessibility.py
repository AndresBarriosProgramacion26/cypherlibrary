"""Reader accessibility: landmarks, labels, focus, forced colours.

The reader is the surface a non-technical person actually uses, and
some of those readers navigate by keyboard, screen reader, touch, or
a forced-colours (high-contrast) system theme. Before this slice every
page was a bare ``<nav>`` plus loose body content -- no landmark to
jump to, no skip link past the navigation, the search box labelled
only by its placeholder (which vanishes as soon as typing starts and
is not a label at all), keyboard focus left to whatever faint default
the browser drew, and the reader's own colours fighting a
forced-colours theme instead of yielding to it. No script is involved:
the no-script CSP is unchanged.
"""

from cypherlibrary import Identity, Node
from cypherlibrary.reader import Reader


def _pages():
    node = Node(name="accessible-shelf")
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
        "collections": reader.collections_page().decode(),
    }


def test_every_page_has_landmarks_and_a_skip_link():
    for name, page in _pages().items():
        assert '<a class="skip" href="#main">Skip to content</a>' in page, name
        assert '<nav aria-label="Library">' in page, name
        assert '<main id="main" tabindex="-1">' in page, name
        assert "</main>" in page and page.endswith("</footer></body></html>"), name
        # The skip link comes before the navigation it skips.
        assert page.index('class="skip"') < page.index("<nav"), name
        # Exactly one main landmark per page.
        assert page.count("<main") == 1, name


def test_search_box_has_a_real_label_not_only_a_placeholder():
    page = _pages()["home"]
    assert 'aria-label="Search title, author, tags"' in page
    # The placeholder stays as a hint; it is no longer the only name.
    assert 'placeholder="Search title, author, tags…"' in page


def test_keyboard_focus_is_clearly_visible_in_both_themes():
    page = _pages()["home"]
    assert ":focus-visible" in page
    # The focus outline takes the link colour variable: the
    # bronze gold by default, the antique gold in the dark
    # palette the system theme selects.
    assert "outline:3px solid var(--link)" in page
    assert "--link:#7a5410" in page
    dark = page.split("@media (prefers-color-scheme:dark)", 1)[1]
    assert "--link:#d9b45c" in dark
    # The skip link is off-screen until focused, then shown.
    assert ".skip{position:absolute;left:-9999px" in page
    assert ".skip:focus{left:0}" in page


def test_forced_colours_theme_is_respected():
    page = _pages()["home"]
    assert "@media (forced-colors:active)" in page
    # Forced colours come after the theme rules, so a chosen
    # theme cannot fight the system's forced palette.
    assert page.index("@media (forced-colors:active)") > \
        page.index("@media (prefers-color-scheme:dark)")
    forced = page.split("@media (forced-colors:active)", 1)[1]
    for token in ("LinkText", "Highlight", "HighlightText", "CanvasText"):
        assert token in forced, token


def test_touch_targets_are_not_fiddly():
    page = _pages()["home"]
    assert "nav a{display:inline-block;padding:.55rem .35rem}" in page
    assert "button,input[type=search]{min-height:2.75rem}" in page
