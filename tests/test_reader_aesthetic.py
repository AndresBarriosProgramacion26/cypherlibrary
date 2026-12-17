"""Reader visible aesthetic: a classic library, seen at a glance.

The reader is the face of CypherLibrary (LIV), and its look is a
requirement, not decoration after the fact: a deep dark ground
with antique gold at night, parchment with bronze gold by day,
elegant serif titles, a masthead naming the library, shelf
cards with a gold spine, and a reading page set like a book
page with a drop cap. All of it is the reader's own inline
stylesheet and fixed chrome text — no remote font, image, or
script is fetched, so a cheap phone offline sees the same page,
and the no-script CSP is unchanged. The reader's theme choice
(system/light/dark) still decides which palette shows; print
and forced colours still win over both.
"""

import http.client
import re

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.reader import Reader


def _pages():
    node = Node(name="aesthetic-shelf")
    curator = Identity.generate()
    record = node.add_work(
        b"Chapter one.\n\nIt begins quietly.\n", curator,
        title="A Book", author="An Author",
        language="en", license="Public domain", format="txt",
    )
    reader = Reader(node)
    return {
        "home": reader.home().decode(),
        "help": reader.help_page().decode(),
        "work": reader.work_page(record.work_id).decode(),
        "read": reader.read_page(record.work_id).decode(),
        "collections": reader.collections_page().decode(),
        "display": reader.display_page().decode(),
    }


def _style(page):
    return page.split("<style>", 1)[1].split("</style>", 1)[0]


def _contrast(foreground, background):
    def luminance(hex_colour):
        channels = [int(hex_colour[i:i + 2], 16) / 255
                    for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.03928
                  else ((c + 0.055) / 1.055) ** 2.4
                  for c in channels]
        return (0.2126 * linear[0] + 0.7152 * linear[1]
                + 0.0722 * linear[2])

    light = max(luminance(foreground), luminance(background))
    dark = min(luminance(foreground), luminance(background))
    return (light + 0.05) / (dark + 0.05)


def test_every_page_wears_the_masthead_and_footer():
    for name, page in _pages().items():
        assert '<header class="masthead">' in page, name
        assert ('<p class="brand"><a href="/">CypherLibrary '
                '<span class="liv">(LIV)</span></a></p>') in page, name
        assert ("<p class=\"tagline\">A library no one can burn.</p>"
                in page), name
        assert ("<footer>LIV keeps, VOX speaks — copies live on "
                "volunteers' shelves.</footer>") in page, name
        # The masthead frames the page; it never replaces the
        # landmarks: skip link first, then navigation, then main.
        assert page.index('class="skip"') < page.index("<header"), name
        assert page.index("<nav") < page.index("<main"), name
        assert page.index("</main>") < page.index("<footer>"), name


def test_palettes_are_parchment_by_day_and_deep_dark_by_night():
    style = _style(_pages()["home"])
    # Day: parchment paper, bronze-gold links and rules.
    for variable in ("--paper:#fdfcf8", "--link:#7a5410",
                     "--gold:#9a7414", "--shelf:#fffdf4"):
        assert variable in style, variable
    # Night, both ways it can be chosen: deep dark ground,
    # antique gold, warm ink.
    for selector in ("body.theme-dark{", "body.theme-system{"):
        block = style.split(selector, 1)[1].split("}", 1)[0]
        for variable in ("--paper:#14100b", "--link:#d9b45c",
                         "--gold:#c9a227", "--ink:#ece2cc"):
            assert variable in block, (selector, variable)


def test_gold_and_ink_stay_readable_in_both_palettes():
    # WCAG AA for normal text is 4.5:1; links, body ink, and
    # muted meta text clear it on their own ground in both
    # palettes, so the gold is never bought with legibility.
    assert _contrast("#7a5410", "#fdfcf8") >= 4.5
    assert _contrast("#1a1a1a", "#fdfcf8") >= 4.5
    assert _contrast("#5c5340", "#fdfcf8") >= 4.5
    assert _contrast("#d9b45c", "#14100b") >= 4.5
    assert _contrast("#ece2cc", "#14100b") >= 4.5
    assert _contrast("#c2b498", "#14100b") >= 4.5
    # Button labels too, on their gold ground.
    assert _contrast("#ffffff", "#8a6410") >= 4.5
    assert _contrast("#1d1607", "#c9a227") >= 4.5


def test_titles_shelf_and_reading_page_look_like_a_library():
    style = _style(_pages()["home"])
    # Elegant serif first, system fonts only — nothing fetched.
    assert ('font-family:"Iowan Old Style","Palatino Linotype",'
            "Palatino,Georgia,serif") in style
    # Centred title over a double gold rule; small-caps sections.
    assert "h1{font-size:2.05rem" in style
    assert "border-bottom:3px double var(--gold)" in style
    assert "h2{font-variant:small-caps" in style
    # Shelf cards carry a gold spine, like a bound book's.
    assert "border-left:4px solid var(--gold)" in style
    assert ".work>a:first-child{font-size:1.18rem" in style
    # The reading page is set like a book page, drop cap and all.
    assert "article{background:var(--shelf)" in style
    assert "article>p:first-of-type::first-letter" in style
    # Search is framed; buttons wear the gold.
    assert 'form[action="/search"]{background:var(--wash)' in style
    assert "button{background:var(--btn-bg)" in style


def test_aesthetic_fetches_nothing_and_keeps_the_csp():
    for name, page in _pages().items():
        style = _style(page)
        # No remote asset of any kind: the look must survive
        # offline on a cheap phone.
        assert "@import" not in style, name
        assert "@font-face" not in style, name
        assert "url(" not in style, name
        assert "<script" not in page, name
        # The only <link> allowed is the shelf's own favicon (the
        # app window's icon), served locally at /favicon.svg.
        links = re.findall(r"<link[^>]*>", page)
        assert links == ['<link rel="icon" href="/favicon.svg" '
                         'type="image/svg+xml">'], (name, links)
        assert not re.search(r'(?:src|href)="https?://', page), name
    # The no-script CSP header is exactly what it was.
    node = Node(name="aesthetic-csp-shelf")
    server, base = serve_reader_in_thread(node)
    try:
        conn = http.client.HTTPConnection(
            base.split("://", 1)[1], timeout=5)
        conn.request("GET", "/")
        response = conn.getresponse()
        response.read()
        assert response.getheader("Content-Security-Policy") == (
            "default-src 'none'; style-src 'unsafe-inline'; "
            "img-src 'self'; form-action 'self'; "
            "base-uri 'none'; frame-ancestors 'none'")
        assert response.getheader("X-Content-Type-Options") == "nosniff"
        conn.close()
    finally:
        server.shutdown()


def test_hostile_catalog_text_stays_escaped_in_the_new_chrome():
    node = Node(name="hostile-shelf")
    curator = Identity.generate()
    record = node.add_work(
        b"Text.\n", curator,
        title='<script>alert(1)</script>', author='"><b>Evil</b>',
        language="en", license="Public domain", format="txt",
    )
    reader = Reader(node)
    for page in (reader.home().decode(),
                 reader.work_page(record.work_id).decode()):
        assert "<script>alert(1)</script>" not in page
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
        assert '"><b>Evil</b>' not in page


def test_print_and_forced_colours_still_win_over_the_theme():
    style = _style(_pages()["home"])
    printed = style.split("@media print{", 1)[1]
    # Paper gets the work, not the masthead, footer, or cards.
    assert "header,footer,nav,.skip,form{display:none!important}" \
        in printed
    assert "article,.work{border:none!important" in printed
    assert "color:#000;background:#fff" in printed
    forced = style.split("@media (forced-colors:active){", 1)[1]
    assert ".brand a,.brand .liv,.tagline,footer,h2{color:CanvasText}" \
        in forced
