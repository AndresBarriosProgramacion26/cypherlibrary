"""Reader display settings: size, typeface, spacing, theme, width,
alignment, paragraph spacing.

Reading comfort is personal state like progress: persisted beside
the node, never synced or bundled, loaded as hostile input (it can
arrive via a restored backup or copied shelf), and only ever
allowlisted words — a planted value must fall back to defaults,
never reach the stylesheet as CSS.
"""

import http.client
import json
import os
import re
import urllib.parse
import zipfile

import pytest

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.backup import create_backup, restore_backup
from cypherlibrary.bundle import export_bundle
from cypherlibrary.display import (
    ALIGNMENTS,
    LINE_SPACINGS,
    PARAGRAPH_SPACINGS,
    READING_WIDTHS,
    MAX_FILE_BYTES,
    TEXT_SIZES,
    THEMES,
    TYPEFACES,
    DisplaySettings,
)
from cypherlibrary.reader import Reader
from cypherlibrary.reading import ReadingState


def test_defaults_in_memory_and_on_empty_shelf(tmp_path):
    for settings in (DisplaySettings(), DisplaySettings(tmp_path)):
        assert settings.text_size == "default"
        assert settings.typeface == "serif"
        assert settings.line_spacing == "default"
        assert settings.theme == "system"
        assert settings.width == "default"
        assert settings.alignment == "left"
        assert settings.paragraph_spacing == "default"
        assert settings.body_class() == \
            "text-default font-serif spacing-default theme-system " \
            "width-default align-left para-default"
    # Reading defaults writes nothing.
    assert not (tmp_path / "display.json").exists()


def test_every_allowlisted_combination_round_trips(tmp_path):
    for text_size in TEXT_SIZES:
        for typeface in TYPEFACES:
            for line_spacing in LINE_SPACINGS:
                for theme in THEMES:
                    for width in READING_WIDTHS:
                        for alignment in ALIGNMENTS:
                            for paragraph in PARAGRAPH_SPACINGS:
                                DisplaySettings(tmp_path).set(
                                    text_size, typeface,
                                    line_spacing, theme, width,
                                    alignment, paragraph)
                                loaded = DisplaySettings(tmp_path)
                                assert (loaded.text_size,
                                        loaded.typeface,
                                        loaded.line_spacing,
                                        loaded.theme, loaded.width,
                                        loaded.alignment,
                                        loaded.paragraph_spacing) == \
                                    (text_size, typeface,
                                     line_spacing, theme, width,
                                     alignment, paragraph)
                                assert loaded.body_class() == \
                                    f"text-{text_size} " \
                                    f"font-{typeface} " \
                                    f"spacing-{line_spacing} " \
                                    f"theme-{theme} " \
                                    f"width-{width} " \
                                    f"align-{alignment} " \
                                    f"para-{paragraph}"
    saved = json.loads((tmp_path / "display.json").read_text())
    assert set(saved) == {"language", "text_size", "typeface",
                          "line_spacing", "theme", "width",
                          "alignment", "paragraph_spacing"}
    if os.name == "posix":
        # Personal state, owner-only like reading.json.
        assert (tmp_path / "display.json").stat().st_mode & 0o777 == 0o600


def test_set_validates_and_rolls_back_on_save_failure(tmp_path,
                                                      monkeypatch):
    settings = DisplaySettings(tmp_path)
    settings.set("large", "sans", "relaxed", "dark", "wide",
                 "justified", "relaxed")
    for bad in (("huge", "serif", "default", "system", "default",
                 "left", "default"),
                ("large", "mono", "default", "system", "default",
                 "left", "default"),
                ("large", "sans", "double", "system", "default",
                 "left", "default"),
                ("large", "sans", "relaxed", "sepia", "default",
                 "left", "default"),
                ("large", "sans", "relaxed", "dark", "full", "left",
                 "default"),
                ("large", "sans", "relaxed", "dark", None, "left",
                 "default"),
                (None, "serif", "default", "system", "default",
                 "left", "default"),
                ("large", 3, "default", "system", "default", "left",
                 "default"),
                ("large", "sans", None, "system", "default", "left",
                 "default"),
                ("large", "sans", "relaxed", None, "default", "left",
                 "default"),
                ("large", "sans", "relaxed", "dark", "wide",
                 "center", "default"),
                ("large", "sans", "relaxed", "dark", "wide", None,
                 "default"),
                ("large", "sans", "relaxed", "dark", "wide",
                 "justified", "double"),
                ("large", "sans", "relaxed", "dark", "wide",
                 "justified", None),
                ("large", "sans", "relaxed", "dark", "wide",
                 "justified", 1.7),
                ("", "", "", "", "", "", "")):
        with pytest.raises(ValueError):
            settings.set(*bad)
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme,
            settings.width, settings.alignment,
            settings.paragraph_spacing) == \
        ("large", "sans", "relaxed", "dark", "wide", "justified",
         "relaxed")

    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(settings, "_save", fail)
    with pytest.raises(OSError):
        settings.set("small", "serif", "compact", "light", "narrow",
                     "left", "compact")
    # Memory matches what a restart would load from disk.
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme,
            settings.width, settings.alignment,
            settings.paragraph_spacing) == \
        ("large", "sans", "relaxed", "dark", "wide", "justified",
         "relaxed")
    assert DisplaySettings(tmp_path).theme == "dark"
    assert DisplaySettings(tmp_path).width == "wide"
    assert DisplaySettings(tmp_path).alignment == "justified"
    assert DisplaySettings(tmp_path).paragraph_spacing == "relaxed"


HOSTILE = [
    "{not json",
    json.dumps(["large", "sans"]),
    json.dumps({"text_size": "large"}),  # missing field
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "extra": "field"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed",
                "css": "body{display:none}"}),
    # The legacy shape plus anything else is not the legacy shape.
    json.dumps({"text_size": "large", "typeface": "sans",
                "extra": "field"}),
    # Omitting any field other than the later-added spacing, or
    # carrying spacing alone, is not a shape this module wrote.
    json.dumps({"typeface": "sans", "line_spacing": "relaxed"}),
    json.dumps({"text_size": "large", "line_spacing": "relaxed"}),
    json.dumps({"line_spacing": "relaxed"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "double"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed}body{display:none"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": None}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": 1.85}),
    # CSS-injection-shaped values are not allowlisted words.
    json.dumps({"text_size": "large}body{display:none",
                "typeface": "sans"}),
    json.dumps({"text_size": "large",
                "typeface": "serif;background:url(x)"}),
    json.dumps({"text_size": 2, "typeface": "sans"}),
    json.dumps({"text_size": "large", "typeface": None}),
    json.dumps({"text_size": True, "typeface": ["sans"]}),
    json.dumps({"text_size": "LARGE", "typeface": "SANS"}),
    # Theme values off the allowlist, in the full current shape.
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "sepia"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed",
                "theme": "dark}body{display:none"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": None}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": 1}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "DARK"}),
    # The three-field legacy shape plus anything else, and shapes
    # carrying a theme but missing an older field, are not shapes
    # this module wrote.
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "extra": "field",
                "theme": "dark"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "theme": "dark"}),
    json.dumps({"text_size": "large", "line_spacing": "relaxed",
                "theme": "dark"}),
    json.dumps({"theme": "dark"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "full"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide}body{max-width:none"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": None}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "theme": "dark", "width": "wide",
             "alignment": "justified"}),
    json.dumps({"width": "wide",
             "alignment": "justified"}),
    # Alignment values off the allowlist, in the full current
    # shape, and the five-field legacy shape plus anything else.
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "center"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide",
                "alignment": "justified}body{text-align:right"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": None}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "JUSTIFIED"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "extra": "field"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "width": "wide",
                "alignment": "justified"}),
    json.dumps({"alignment": "justified"}),
    # Paragraph-spacing values off the allowlist, in the full
    # current shape, and the six-field legacy shape plus
    # anything else.
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "justified",
                "paragraph_spacing": "double"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "justified",
                "paragraph_spacing":
                    "relaxed}body{margin-top:99em"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "justified",
                "paragraph_spacing": None}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "justified",
                "paragraph_spacing": 1.7}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "justified",
                "paragraph_spacing": "RELAXED"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "width": "wide", "alignment": "justified",
                "extra": "field"}),
    json.dumps({"text_size": "large", "typeface": "sans",
                "line_spacing": "relaxed", "theme": "dark",
                "alignment": "justified",
                "paragraph_spacing": "relaxed"}),
    json.dumps({"paragraph_spacing": "relaxed"}),
    "[" * 500 + "]" * 500,  # nested past the depth cap
]


@pytest.mark.parametrize("payload", HOSTILE)
def test_hostile_file_falls_back_to_defaults(tmp_path, payload):
    (tmp_path / "display.json").write_text(payload, encoding="utf-8")
    settings = DisplaySettings(tmp_path)
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme,
            settings.width, settings.alignment,
            settings.paragraph_spacing) == \
        ("default", "serif", "default", "system", "default",
         "left", "default")


def test_legacy_file_without_line_spacing_loads_with_default(tmp_path):
    # Written before line spacing existed: exactly the two older
    # fields. The reader's earlier choice survives, spacing and
    # theme are the defaults, and the next save writes all seven
    # fields.
    (tmp_path / "display.json").write_text(json.dumps(
        {"text_size": "extra-large", "typeface": "sans"}),
        encoding="utf-8")
    settings = DisplaySettings(tmp_path)
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme) == \
        ("extra-large", "sans", "default", "system")
    settings.set("extra-large", "sans", "compact", "light",
                 "narrow", "justified", "compact")
    saved = json.loads((tmp_path / "display.json").read_text())
    assert saved == {"language": "en", "text_size": "extra-large", "typeface": "sans",
                     "line_spacing": "compact", "theme": "light",
                     "width": "narrow", "alignment": "justified",
                     "paragraph_spacing": "compact"}


def test_legacy_file_without_theme_loads_with_system(tmp_path):
    # Written before the theme existed: exactly the three older
    # fields. The reader's earlier choices survive, the theme
    # follows the system as it did before, and the next save
    # writes all eight fields.
    (tmp_path / "display.json").write_text(json.dumps(
        {"text_size": "large", "typeface": "sans",
         "line_spacing": "relaxed"}), encoding="utf-8")
    settings = DisplaySettings(tmp_path)
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme) == \
        ("large", "sans", "relaxed", "system")
    settings.set("large", "sans", "relaxed", "dark", "wide",
                 "justified", "relaxed")
    saved = json.loads((tmp_path / "display.json").read_text())
    assert saved == {"language": "en", "text_size": "large", "typeface": "sans",
                     "line_spacing": "relaxed", "theme": "dark",
                     "width": "wide", "alignment": "justified",
                     "paragraph_spacing": "relaxed"}


def test_legacy_file_without_width_loads_with_default(tmp_path):
    # Written before the reading width existed: exactly the four
    # older fields. Earlier choices survive, the width is the
    # default column, and the next save writes all eight fields.
    (tmp_path / "display.json").write_text(json.dumps(
        {"text_size": "large", "typeface": "sans",
         "line_spacing": "relaxed", "theme": "dark"}),
        encoding="utf-8")
    settings = DisplaySettings(tmp_path)
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme,
            settings.width) == \
        ("large", "sans", "relaxed", "dark", "default")
    settings.set("large", "sans", "relaxed", "dark", "narrow",
                 "justified", "relaxed")
    saved = json.loads((tmp_path / "display.json").read_text())
    assert saved == {"language": "en", "text_size": "large", "typeface": "sans",
                     "line_spacing": "relaxed", "theme": "dark",
                     "width": "narrow", "alignment": "justified",
                     "paragraph_spacing": "relaxed"}


def test_legacy_file_without_alignment_loads_with_left(tmp_path):
    # Written before text alignment existed: exactly the five
    # older fields. Earlier choices survive, alignment is the
    # left-aligned appearance the reader always had and the
    # paragraph gap is the default one, and the next save writes
    # all eight fields.
    (tmp_path / "display.json").write_text(json.dumps(
        {"text_size": "large", "typeface": "sans",
         "line_spacing": "relaxed", "theme": "dark",
         "width": "wide"}), encoding="utf-8")
    settings = DisplaySettings(tmp_path)
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme,
            settings.width, settings.alignment,
            settings.paragraph_spacing) == \
        ("large", "sans", "relaxed", "dark", "wide", "left",
         "default")
    settings.set("large", "sans", "relaxed", "dark", "wide",
                 "justified", "relaxed")
    saved = json.loads((tmp_path / "display.json").read_text())
    assert saved == {"language": "en", "text_size": "large", "typeface": "sans",
                     "line_spacing": "relaxed", "theme": "dark",
                     "width": "wide", "alignment": "justified",
                     "paragraph_spacing": "relaxed"}


def test_legacy_file_without_paragraph_spacing_loads_with_default(
        tmp_path):
    # Written before paragraph spacing existed: exactly the six
    # older fields. Earlier choices survive, the paragraph gap
    # is the default one the reader always had, and the next
    # save writes all eight fields.
    (tmp_path / "display.json").write_text(json.dumps(
        {"text_size": "large", "typeface": "sans",
         "line_spacing": "relaxed", "theme": "dark",
         "width": "wide", "alignment": "justified"}),
        encoding="utf-8")
    settings = DisplaySettings(tmp_path)
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme,
            settings.width, settings.alignment,
            settings.paragraph_spacing) == \
        ("large", "sans", "relaxed", "dark", "wide", "justified",
         "default")
    assert settings.body_class().endswith("para-default")
    settings.set("large", "sans", "relaxed", "dark", "wide",
                 "justified", "compact")
    saved = json.loads((tmp_path / "display.json").read_text())
    assert saved == {"language": "en", "text_size": "large", "typeface": "sans",
                     "line_spacing": "relaxed", "theme": "dark",
                     "width": "wide", "alignment": "justified",
                     "paragraph_spacing": "compact"}


def test_oversized_file_is_refused_unread(tmp_path):
    payload = json.dumps({"text_size": "large", "typeface": "sans",
                          "line_spacing": "relaxed", "theme": "dark",
                     "width": "wide",
                     "alignment": "justified",
                     "paragraph_spacing": "relaxed"})
    payload += " " * (MAX_FILE_BYTES + 1)
    (tmp_path / "display.json").write_text(payload, encoding="utf-8")
    assert DisplaySettings(tmp_path).text_size == "default"


def test_symlink_is_not_followed_and_save_replaces_it(tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(
        {"text_size": "large", "typeface": "sans",
         "line_spacing": "relaxed", "theme": "dark"}),
        encoding="utf-8")
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    (shelf / "display.json").symlink_to(outside)
    assert DisplaySettings(shelf).text_size == "default"
    DisplaySettings(shelf).set("small", "sans", "compact", "light",
                               "narrow", "left", "compact")
    # The link itself was replaced; its target was never written.
    assert not (shelf / "display.json").is_symlink()
    assert json.loads(outside.read_text())["text_size"] == "large"
    assert DisplaySettings(shelf).text_size == "small"


def test_hostile_value_never_reaches_the_page(tmp_path):
    node = Node(name="display-shelf", path=tmp_path)
    (tmp_path / "display.json").write_text(json.dumps({
        "text_size": "x}body{display:none}/*",
        "typeface": "y;background:red",
        "line_spacing": "z;line-height:99",
        "theme": "w}body{background:red",
        "width": "x}body{max-width:none",
        "alignment": "x}body{text-align:right",
        "paragraph_spacing": "x}body{margin-top:99em",
    }), encoding="utf-8")
    page = Reader(node).home().decode()
    assert 'class="text-default font-serif spacing-default ' \
        'theme-system width-default align-left para-default"' \
        in page
    assert "display:none}/*" not in page
    assert "background:red" not in page
    assert "line-height:99" not in page
    assert "x}body" not in page
    assert "text-align:right" not in page
    assert "margin-top:99em" not in page


def test_reader_pages_carry_the_chosen_class(tmp_path):
    node = Node(name="display-shelf", path=tmp_path)
    record = node.add_work(b"Chapter one.\n", Identity.generate(),
                           title="A Book", format="txt")
    DisplaySettings(tmp_path).set(
        "extra-large", "sans", "relaxed", "dark", "wide",
        "justified", "relaxed")
    reader = Reader(node)
    for page in (reader.home(), reader.help_page(),
                 reader.display_page(), reader.collections_page(),
                 reader.work_page(record.work_id),
                 reader.read_page(record.work_id)):
        assert 'class="text-extra-large font-sans ' \
            'spacing-relaxed theme-dark width-wide ' \
            'align-justified para-relaxed"' in page.decode()
    # The stylesheet defines the fixed classes and print sizes.
    home = reader.home().decode()
    assert "body.text-small{font-size:.9rem}" in home
    assert "body.text-large{font-size:1.15rem}" in home
    assert "body.text-extra-large{font-size:1.35rem}" in home
    assert "body.font-sans,body.font-sans pre{" in home
    assert "font-size:1.02em" in home  # pre scales with the setting
    # Spacing is a fixed body class only: no element rule, so a
    # book's own stated leading (an inline style on its block)
    # still wins over the value inherited from the page.
    assert "body.spacing-compact{line-height:1.35}" in home
    assert "body.spacing-relaxed{line-height:1.85}" in home
    assert "body.width-narrow{max-width:36rem}" in home
    assert "body.width-wide{max-width:60rem}" in home
    # Alignment is a fixed body class scoped to the reading text
    # (and the display page's sample), never the chrome: no rule
    # justifies the body itself, preformatted text stays left,
    # and a book's own stated alignment (an inline style on its
    # block) still wins over the value inherited from the article.
    assert "body.align-left article,body.align-left .sample" \
        "{text-align:left}" in home
    assert "body.align-justified article,body.align-justified " \
        ".sample{\ntext-align:justify}" in home
    assert "body.align-justified article pre{text-align:left}" \
        in home
    assert "body.align-justified{text-align" not in home
    assert "p{line-height" not in home
    # Paragraph spacing is a fixed body class scoped to the
    # reading text (article paragraphs and the display page's
    # sample), never the chrome: no rule sets margins on the
    # body itself or on preformatted text, the default step is
    # the one-em paragraph margin the browser always gave these
    # paragraphs (so the default appearance is unchanged), and
    # a book's own stated paragraph margin (an inline style on
    # its block) still wins over the stylesheet.
    assert "body.para-compact article p,body.para-compact " \
        ".sample{\nmargin-top:.35em;margin-bottom:.35em}" in home
    assert "body.para-default article p,body.para-default " \
        ".sample{\nmargin-top:1em;margin-bottom:1em}" in home
    assert "body.para-relaxed article p,body.para-relaxed " \
        ".sample{\nmargin-top:1.7em;margin-bottom:1.7em}" in home
    assert "body.para-relaxed{margin" not in home
    assert "para-relaxed article pre" not in home
    assert "para-compact article pre" not in home
    # Theme is a fixed body class swapping the chrome palette:
    # dark chosen outright, light kept outright, and system
    # swapping only under a dark system. color-scheme follows
    # the choice so form controls and scrollbars match.
    assert "body.theme-light{color-scheme:light}" in home
    assert "body.theme-dark{" in home
    assert "--paper:#081a12" in home
    assert "color-scheme:dark" in home
    system_dark = home.split(
        "@media (prefers-color-scheme:dark)", 1)[1]
    assert "body.theme-system{" in system_dark
    # Forced colours and print come after the theme rules and
    # win over any chosen theme.
    assert home.index("@media (forced-colors:active)") > \
        home.index("@media (prefers-color-scheme:dark)")
    assert home.index("@media print{") > \
        home.index("@media (forced-colors:active)")
    print_block = home.split("@media print{", 1)[1]
    # The theme does not print: colour scheme forced light.
    assert "body.theme-system,body.theme-light,body.theme-dark" \
        "{color-scheme:light}" in print_block
    assert "body.text-large{font-size:13pt}" in print_block
    assert "body.text-extra-large{font-size:15pt}" in print_block
    # No print override: the chosen line spacing, alignment,
    # and paragraph spacing print too, like the text size.
    assert "line-height" not in print_block
    assert "text-align" not in print_block
    assert "margin-top" not in print_block
    assert "body,body.width-narrow,body.width-wide" \
        "{max-width:none}" in print_block
    assert '<a href="/display">Display</a>' in home


def test_display_page_form_shows_current_values(tmp_path):
    node = Node(name="display-shelf", path=tmp_path)
    DisplaySettings(tmp_path).set("large", "sans", "compact", "dark",
                                  "wide", "justified", "relaxed")
    page = Reader(node).display_page().decode()
    assert '<form action="/display" method="post">' in page
    assert '<label>Text size <select name="text_size">' in page
    assert '<option value="large" selected>Large</option>' in page
    assert '<option value="extra-large">Extra large</option>' in page
    assert '<label>Typeface <select name="typeface">' in page
    assert '<option value="sans" selected>Sans-serif</option>' in page
    assert '<label>Line spacing <select name="line_spacing">' in page
    assert '<option value="compact" selected>Compact</option>' in page
    assert '<option value="relaxed">Relaxed</option>' in page
    assert '<label>Theme <select name="theme">' in page
    assert '<option value="system">System</option>' in page
    assert '<option value="light">Light</option>' in page
    assert '<option value="dark" selected>Dark</option>' in page
    assert '<label>Reading width <select name="width">' in page
    assert '<option value="narrow">Narrow</option>' in page
    assert '<option value="wide" selected>Wide</option>' in page
    assert '<label>Text alignment <select name="alignment">' in page
    assert '<option value="left">Left</option>' in page
    assert '<option value="justified" selected>Justified</option>' \
        in page
    assert '<label>Paragraph spacing ' \
        '<select name="paragraph_spacing">' in page
    assert '<option value="compact">Compact</option>' in page
    assert '<option value="default">Default</option>' in page
    assert '<option value="relaxed" selected>Relaxed</option>' \
        in page
    assert "kept only on this machine" in page
    assert "quick brown fox" in page
    # Two sample paragraphs, so the paragraph gap itself shows.
    assert page.count('<p class="sample">') == 2
    assert "second sample paragraph" in page
    help_page = Reader(node).help_page().decode()
    assert '<a href="/display">display page</a>' in help_page


def _request(base, method, path, body=None):
    conn = http.client.HTTPConnection(base.split("://", 1)[1], timeout=5)
    headers = {"Content-Type": "application/x-www-form-urlencoded"} \
        if body is not None else {}
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    data = response.read()
    result = (response.status, dict(response.getheaders()), data)
    conn.close()
    return result


def test_display_post_flow_and_guards(tmp_path):
    node = Node(name="display-shelf", path=tmp_path)
    server, base = serve_reader_in_thread(node)
    try:
        status, _, body = _request(base, "GET", "/display")
        assert status == 200
        token = re.search(r'name="token" value="([0-9a-f]+)"',
                          body.decode()).group(1)

        # Another website can post here but cannot read the token.
        form = urllib.parse.urlencode(
            {"token": "wrong", "text_size": "large", "typeface": "sans",
             "line_spacing": "relaxed", "theme": "dark",
             "width": "wide",
             "alignment": "justified",
             "paragraph_spacing": "relaxed"})
        status, _, _ = _request(base, "POST", "/display", form)
        assert status == 403
        assert DisplaySettings(tmp_path).text_size == "default"

        form = urllib.parse.urlencode(
            {"token": token, "text_size": "enormous",
             "typeface": "sans", "line_spacing": "relaxed",
             "theme": "dark"})
        status, _, _ = _request(base, "POST", "/display", form)
        assert status == 400
        assert DisplaySettings(tmp_path).text_size == "default"

        # A spacing or theme off the allowlist, or a form missing
        # either (an old cached page), is refused whole like any
        # invalid value.
        for fields in ({"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed}body{display:none",
                        "theme": "dark", "width": "wide",
                        "alignment": "justified",
                        "paragraph_spacing": "relaxed"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans", "theme": "dark",
                        "width": "wide",
                        "alignment": "justified",
                        "paragraph_spacing": "relaxed"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed",
                        "theme": "dark}body{display:none",
                        "width": "wide",
                        "alignment": "justified",
                        "paragraph_spacing": "relaxed"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed",
                        "theme": "dark",
                        "width": "wide}body{max-width:none"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed",
                        "theme": "dark"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed",
                        "theme": "dark", "width": "wide",
                        "alignment": "justified}body{display:none",
                        "paragraph_spacing": "relaxed"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed",
                        "theme": "dark", "width": "wide",
                        "paragraph_spacing": "relaxed"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed",
                        "theme": "dark", "width": "wide",
                        "alignment": "justified",
                        "paragraph_spacing":
                            "relaxed}body{display:none"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed",
                        "theme": "dark", "width": "wide",
                        "alignment": "justified"},
                       {"token": token, "text_size": "large",
                        "typeface": "sans",
                        "line_spacing": "relaxed"}):
            form = urllib.parse.urlencode(fields)
            status, _, _ = _request(base, "POST", "/display", form)
            assert status == 400
            assert DisplaySettings(tmp_path).text_size == "default"

        # Oversized forms are refused before parsing, as /progress.
        status, _, _ = _request(base, "POST", "/display",
                                "token=" + token + "&pad=" + "x" * 9000)
        assert status == 413

        form = urllib.parse.urlencode(
            {"token": token, "text_size": "large", "typeface": "sans",
             "line_spacing": "relaxed", "theme": "dark",
             "width": "wide",
             "alignment": "justified",
             "paragraph_spacing": "relaxed"})
        status, headers, _ = _request(base, "POST", "/display", form)
        assert status == 303 and headers["Location"] == "/display"
        assert DisplaySettings(tmp_path).text_size == "large"
        assert DisplaySettings(tmp_path).line_spacing == "relaxed"
        assert DisplaySettings(tmp_path).theme == "dark"
        assert DisplaySettings(tmp_path).width == "wide"
        assert DisplaySettings(tmp_path).alignment == "justified"
        assert DisplaySettings(tmp_path).paragraph_spacing == \
            "relaxed"

        status, _, body = _request(base, "GET", "/")
        assert status == 200
        assert 'class="text-large font-sans spacing-relaxed ' \
            'theme-dark width-wide align-justified para-relaxed"' \
            in body.decode()
        # The 404 page carries the reader's settings too.
        status, _, body = _request(base, "GET", "/no-such-page")
        assert status == 404
        assert 'class="text-large font-sans spacing-relaxed ' \
            'theme-dark width-wide align-justified para-relaxed"' \
            in body.decode()
    finally:
        server.shutdown()


def test_settings_never_enter_a_catalog_bundle(tmp_path):
    node = Node(name="display-shelf", path=tmp_path)
    node.add_work(b"Chapter one.\n", Identity.generate(),
                  title="A Book", format="txt")
    DisplaySettings(tmp_path).set(
        "extra-large", "sans", "relaxed", "dark", "wide",
        "justified", "compact")
    bundle = export_bundle(node)
    assert b"display.json" not in bundle
    assert b"text_size" not in bundle
    assert b"extra-large" not in bundle
    assert b"line_spacing" not in bundle
    assert b'"theme"' not in bundle
    assert b'"width"' not in bundle
    assert b'"alignment"' not in bundle
    assert b"justified" not in bundle
    assert b'"paragraph_spacing"' not in bundle


def test_backup_carries_display_json_as_private_state(tmp_path):
    shelf = tmp_path / "shelf"
    node = Node(name="display-shelf", path=shelf)
    node.add_work(b"Chapter one.\n", Identity.generate(),
                  title="A Book", format="txt")
    DisplaySettings(shelf).set("large", "sans", "relaxed", "dark",
                               "wide", "justified", "relaxed")
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    with zipfile.ZipFile(archive) as bundle:
        assert "display.json" in bundle.namelist()
    restored = tmp_path / "restored"
    restore_backup(archive, restored)
    assert (restored / "display.json").read_bytes() == \
        (shelf / "display.json").read_bytes()
    assert DisplaySettings(restored).line_spacing == "relaxed"
    assert DisplaySettings(restored).theme == "dark"
    assert DisplaySettings(restored).width == "wide"
    assert DisplaySettings(restored).alignment == "justified"
    assert DisplaySettings(restored).paragraph_spacing == "relaxed"
    if os.name == "posix":
        assert (restored / "display.json").stat().st_mode & 0o777 == 0o600


DEFAULTS = {"language": "en", "text_size": "default", "typeface": "serif",
            "line_spacing": "default", "theme": "system",
            "width": "default", "alignment": "left",
            "paragraph_spacing": "default"}
NON_DEFAULTS = ("extra-large", "sans", "relaxed", "dark", "wide",
                "justified", "relaxed")


def test_reset_restores_defaults_and_rolls_back_on_failure(
        tmp_path, monkeypatch):
    settings = DisplaySettings(tmp_path)
    settings.set(*NON_DEFAULTS)
    settings.reset()
    assert (settings.text_size, settings.typeface,
            settings.line_spacing, settings.theme, settings.width,
            settings.alignment, settings.paragraph_spacing) == \
        ("default", "serif", "default", "system", "default",
         "left", "default")
    assert json.loads((tmp_path / "display.json").read_text()) == \
        DEFAULTS
    if os.name == "posix":
        # Same owner-only posture as saving.
        assert (tmp_path / "display.json").stat().st_mode & 0o777 \
            == 0o600
    # Resetting at the defaults is harmless and still succeeds.
    settings.reset()
    assert json.loads((tmp_path / "display.json").read_text()) == \
        DEFAULTS
    # In memory (no shelf directory) reset works too.
    memory = DisplaySettings()
    memory.set(*NON_DEFAULTS)
    memory.reset()
    assert memory.body_class() == \
        "text-default font-serif spacing-default theme-system " \
        "width-default align-left para-default"
    # A failed save rolls memory back to what is still on disk,
    # exactly as a failed set does.
    settings.set(*NON_DEFAULTS)

    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(settings, "_save", fail)
    with pytest.raises(OSError):
        settings.reset()
    assert (settings.text_size, settings.theme) == \
        ("extra-large", "dark")
    assert DisplaySettings(tmp_path).text_size == "extra-large"


def test_display_reset_post_flow_and_guards(tmp_path):
    node = Node(name="display-shelf", path=tmp_path)
    record = node.add_work(b"Chapter one.\n", Identity.generate(),
                           title="A Book", format="txt")
    ReadingState(tmp_path).set(record.work_id, "reading", 40,
                               "halfway-ish")
    DisplaySettings(tmp_path).set(*NON_DEFAULTS)
    # Everything except display.json must survive a reset byte
    # for byte: books, reading progress, and the rest of the
    # shelf state are not display choices.
    before = {str(path.relative_to(tmp_path)): path.read_bytes()
              for path in tmp_path.rglob("*") if path.is_file()
              and path.name != "display.json"}
    assert "reading.json" in before
    server, base = serve_reader_in_thread(node)
    try:
        status, _, body = _request(base, "GET", "/display")
        assert status == 200
        page = body.decode()
        assert '<input type="hidden" name="action" ' \
            'value="reset">' in page
        assert '<button type="submit">Reset to defaults</button>' \
            in page
        assert "only puts these display choices on this " \
            "shelf back to their defaults" in page
        assert "does not change your books, your reading " \
            "progress, or the interface language" in page
        token = re.search(r'name="token" value="([0-9a-f]+)"',
                          page).group(1)

        # The same guard as saving: another website can post
        # here but cannot read the token, so a missing or wrong
        # token resets nothing.
        for fields in ({"action": "reset"},
                       {"token": "wrong", "action": "reset"}):
            form = urllib.parse.urlencode(fields)
            status, _, _ = _request(base, "POST", "/display", form)
            assert status == 403
            assert DisplaySettings(tmp_path).text_size == \
                "extra-large"

        # Oversized forms are refused before parsing, as saving.
        status, _, _ = _request(
            base, "POST", "/display",
            "token=" + token + "&action=reset&pad=" + "x" * 9000)
        assert status == 413
        assert DisplaySettings(tmp_path).text_size == "extra-large"

        # An action that is not reset is refused, not guessed at.
        form = urllib.parse.urlencode(
            {"token": token, "action": "delete-everything"})
        status, _, _ = _request(base, "POST", "/display", form)
        assert status == 400
        assert DisplaySettings(tmp_path).text_size == "extra-large"

        form = urllib.parse.urlencode(
            {"token": token, "action": "reset"})
        status, headers, _ = _request(base, "POST", "/display", form)
        assert status == 303 and headers["Location"] == "/display"
        assert json.loads((tmp_path / "display.json").read_text()) \
            == DEFAULTS
        if os.name == "posix":
            assert (tmp_path / "display.json").stat().st_mode \
                & 0o777 == 0o600

        # The reader renders with defaults and the display page
        # shows them selected.
        status, _, body = _request(base, "GET", "/display")
        assert status == 200
        page = body.decode()
        assert 'class="text-default font-serif spacing-default ' \
            'theme-system width-default align-left para-default"' \
            in page
        assert '<option value="default" selected>Default</option>' \
            in page
        assert '<option value="serif" selected>Serif</option>' \
            in page
        assert '<option value="system" selected>System</option>' \
            in page
        assert '<option value="left" selected>Left</option>' in page
        assert "selected>Extra large" not in page
        assert "selected>Dark" not in page
        status, _, body = _request(base, "GET", "/")
        assert status == 200
        assert 'class="text-default font-serif spacing-default ' \
            'theme-system width-default align-left para-default"' \
            in body.decode()

        # Resetting again at the defaults still succeeds.
        status, headers, _ = _request(base, "POST", "/display", form)
        assert status == 303 and headers["Location"] == "/display"
        assert json.loads((tmp_path / "display.json").read_text()) \
            == DEFAULTS
    finally:
        server.shutdown()
    after = {str(path.relative_to(tmp_path)): path.read_bytes()
             for path in tmp_path.rglob("*") if path.is_file()
             and path.name != "display.json"}
    assert after == before
