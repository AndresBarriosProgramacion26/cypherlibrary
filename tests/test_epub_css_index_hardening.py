"""EPUB stylesheet lookup must not scan every rule per element.

Reproduced before the fix: a book inside every stated cap —
2,000 class rules (``MAX_CSS_RULES``) and a chapter of small
paragraphs — made each element rescan all 2,000 rules for each
of the ~15 properties the reader asks about (100 rules x 500
paragraphs already cost ~0.6s; the capped worst case runs to
minutes), so one hostile book could hang the reader. Rules are
now indexed once per chapter (collapsed per selector, bucketed
by property/id/rarest class, memoised on the signature a rule
can see); the cascade answer must stay exactly the plain
scan's, which the differential test below pins down.
"""

import random
import time

from cypherlibrary.epub_text import _CssAlignRule, _sheet_value

from tests.test_epub_stylesheet_alignment import linked


def brute(rules, prop, tag, class_attr, element_id):
    classes = frozenset((class_attr or "").split()[:64])
    best = None
    found = ("", False)
    for rule in rules:
        if rule.prop != prop:
            continue
        if rule.tag not in ("", "*") and rule.tag != tag:
            continue
        if rule.element_id and rule.element_id != (element_id or ""):
            continue
        if not rule.classes <= classes:
            continue
        key = (rule.important, rule.specificity, rule.order)
        if best is None or key > best:
            best = key
            found = (rule.value, rule.important)
    return found


def test_indexed_lookup_matches_plain_scan():
    rng = random.Random(20261213)
    props = ["text-align", "font-style", "display"]
    tags = ["", "*", "p", "h2", "span"]
    class_pool = ["a", "b", "c", "d"]
    ids = ["", "fim", "meio"]
    rules = []
    for order in range(400):
        rules.append(_CssAlignRule(
            tag=rng.choice(tags),
            classes=frozenset(rng.sample(
                class_pool, rng.randrange(0, 3))),
            element_id=rng.choice(ids),
            value=f"v{order}",
            important=rng.random() < 0.2,
            # Duplicate orders on purpose: exact ties keep the
            # earliest rule, as the plain scan did.
            order=rng.randrange(0, 60),
            prop=rng.choice(props)))
    for _ in range(600):
        prop = rng.choice(props + ["visibility"])
        tag = rng.choice(["p", "h2", "span", "div"])
        class_attr = " ".join(rng.sample(
            class_pool + ["junk1", "junk2"], rng.randrange(0, 5)))
        element_id = rng.choice([None, "", "fim", "meio", "outro"])
        assert _sheet_value(rules, prop, tag, class_attr,
                            element_id) == brute(
            rules, prop, tag, class_attr, element_id)


def test_growing_rule_list_is_reindexed():
    rules = [_CssAlignRule(
        tag="", classes=frozenset({"a"}), element_id="",
        value="left", important=False, order=0,
        prop="text-align")]
    assert _sheet_value(rules, "text-align", "p", "a", None) == (
        "left", False)
    # An embedded sheet mid-chapter extends the same list.
    rules.append(_CssAlignRule(
        tag="", classes=frozenset({"a"}), element_id="",
        value="right", important=False, order=1,
        prop="text-align"))
    assert _sheet_value(rules, "text-align", "p", "a", None) == (
        "right", False)


def test_hostile_sheet_and_chapter_stay_fast():
    css = "".join(f".c{i}{{text-align:center}}"
                  for i in range(2000))
    body = "".join(
        f'<p class="c{i % 2000} junk{i}">Palavra {i}.</p>'
        for i in range(5000))
    start = time.monotonic()
    book = linked(body, css)
    elapsed = time.monotonic() - start
    blocks = book.chapters[0].blocks
    assert len(blocks) == 5000
    assert all(block.align == "center" for block in blocks)
    # The plain scan needed well over a minute here; the index
    # answers in about a second even on a slow machine.
    assert elapsed < 20, elapsed


def test_repeated_same_class_rules_stay_fast():
    css = "".join(".c{text-align:left}" for _ in range(1999))
    css += ".c{text-align:right}"
    body = "".join(f'<p class="c">Palavra {i}.</p>'
                   for i in range(5000))
    start = time.monotonic()
    book = linked(body, css)
    elapsed = time.monotonic() - start
    blocks = book.chapters[0].blocks
    assert len(blocks) == 5000
    assert all(block.align == "right" for block in blocks)
    assert elapsed < 20, elapsed
