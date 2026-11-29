"""The paragraphs reader: a checklist printed as paragraphs of running text in a PDF.

The pages here are written as `pdftotext` writes them, with `-layout` and without, and the
checklist on them is invented: this repository ships recipes and not checklist text, and a
page of one's own can hold the shapes a published one happens to hold once.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from manuscript_guard.reporting import RecipeError, build_profile
from manuscript_guard.reporting.paragraphs import (
    VERIFICATION,
    ParagraphsRecipe,
    transcribe_paragraphs,
)

HEAD = ("Imaginary Supplement for", "an invented paper.")
FOOT = "Imaginary footer line"

#: Three invented pages: an introduction, two headings and three items, one whose name runs
#: onto a second line and which runs on over a page, each followed by its explanation and
#: examples, one of which names an item in passing.
PAGES = {
    1: [
        *HEAD,
        "The Imaginary Appendix",
        "Some words introducing the appendix.",
        "OPENING",
        "Item 1. Name of the thing: What the thing is, said",
        "plainly, and why.",
        "Explanation:",
        "A paragraph on the item.",
        FOOT,
    ],
    2: [
        *HEAD,
        "Examples:",
        "An example of the thing. (See also Item 1.)",
        "MIDDLE",
        "Item 2. How the thing was measured and by whom, and",
        "with what: The measures taken, each with its",
        FOOT,
    ],
    3: [
        *HEAD,
        "unit, and who took them.",
        "Explanation:",
        "More words.",
        "Item 3. Limits: What the thing cannot show.",
        "Explanation:",
        "The end.",
        FOOT,
    ],
}

ITEMS = [
    ("1", "OPENING", "Name of the thing", "What the thing is, said plainly, and why."),
    ("2", "MIDDLE", "How the thing was measured and by whom, and with what",
     "The measures taken, each with its unit, and who took them."),
    ("3", "MIDDLE", "Limits", "What the thing cannot show."),
]  # fmt: skip


def layout_of(lines: list[str], *, poppler: bool = True) -> str:
    """A page as `pdftotext -layout` sets it: poppler with a blank line between every two,
    and indented, Xpdf with none and runs of spaces inside a line."""
    if poppler:
        return "\n\n".join(f"   {line}" for line in lines) + "\n\f"
    return "\n".join(line.replace(". ", ".  ", 1) for line in lines) + "\n\f"


def raw_of(lines: list[str], *, joined: bool = False) -> str:
    """A page read without `-layout`: poppler's line by line, or Xpdf's with a paragraph's
    lines run together, the two lines of the running head among them. Both drop a hyphen
    that ends a line, and the break after it, as both builds read SRQR's supplement
    ("study-" and "specific" as "studyspecific", poppler 24.04 and Xpdf 4.00)."""
    text = "\n".join(lines) + "\n"
    while "-\n" in text:
        text = text.replace("-\n", "")
    return (text.replace("\n", " ").rstrip() + "\n" if joined else text) + "\f"


def pages_are(
    monkeypatch: pytest.MonkeyPatch,
    pages: dict[int, list[str]],
    *,
    raw: dict[int, list[str]] | None = None,
    poppler: bool = True,
) -> None:
    from manuscript_guard.reporting import columns

    second = raw if raw is not None else pages

    def run(_path: Path, page: int, *options: str) -> str:
        if "-layout" in options:
            return layout_of(pages[page], poppler=poppler)
        return raw_of(second[page], joined=not poppler)

    monkeypatch.setattr(columns, "run_pdftotext", run)


def recipe(**layout) -> ParagraphsRecipe:
    settings = {
        "pages": [1, 2, 3],
        "start_after": "The Imaginary Appendix",
        "ignore": [*HEAD, FOOT],
        "label": "Item",
        "ends_at": "Explanation:",
        "sections": ["OPENING", "MIDDLE"],
        "items": 3,
        **layout,
    }
    return ParagraphsRecipe.from_layout("x.pdf", settings)


def read(monkeypatch: pytest.MonkeyPatch, pages=PAGES, **layout):
    pages_are(monkeypatch, pages)
    return transcribe_paragraphs(Path("x.pdf"), recipe(**layout))


def without(page: int, line: str) -> dict[int, list[str]]:
    return {**PAGES, page: [one for one in PAGES[page] if one != line]}


def replaced(page: int, old: str, new: str) -> dict[int, list[str]]:
    return {**PAGES, page: [new if one == old else one for one in PAGES[page]]}


# ------------------------------------------------------------------------------ the reading


@pytest.mark.parametrize("poppler", [True, False], ids=["poppler", "xpdf"])
def test_each_item_runs_from_its_label_to_the_line_that_follows_it(
    monkeypatch: pytest.MonkeyPatch, poppler: bool
) -> None:
    """Over a line break, a page break and the running head and foot between, with its name
    running onto a second line; the explanations, the examples and the introduction are
    passed over; and both builds' layouts, and both their second readings, read alike."""
    pages_are(monkeypatch, PAGES, poppler=poppler)
    items, unverified = transcribe_paragraphs(Path("x.pdf"), recipe())
    assert [(i.id, i.section, i.topic, i.text) for i in items] == ITEMS
    assert unverified == []


def test_the_running_head_is_read_into_an_item_unless_it_is_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Known gap (DESIGN.md): a running head left out of `ignore` is read into the item that
    runs over the page, and the second reading holds it there too, so it is not caught."""
    items, unverified = read(monkeypatch, ignore=[FOOT])
    assert items[1].text == (
        "The measures taken, each with its Imaginary Supplement for an invented paper. unit, "
        "and who took them."
    )
    assert unverified == []


@pytest.mark.parametrize(
    ("broken", "carried", "read_as"),
    [("its sex-", "and gender-based plainly, and why.",
      "What the thing is, its sex-and gender-based plainly, and why."),
     ("its step-by-", "step plainly, and why.",
      "What the thing is, its step-by-step plainly, and why.")],
    ids=["suspended", "compound"],
)  # fmt: skip
def test_a_line_that_ends_in_a_hyphen_joins_the_next_with_no_space(
    monkeypatch: pytest.MonkeyPatch, broken: str, carried: str, read_as: str
) -> None:
    """A Known gap (DESIGN.md), as in the rows reader: a line ending in a hyphen joins the
    next with none, so "sex- and gender-based" broken after "sex-" reads "sex-and", and a
    compound broken at its hyphen, "step-by-" and "step", reads as it should. The second
    reading drops the hyphen and the break, "sexand" and "step-bystep", so either way the item
    is named as not found there (round 2 of #862)."""
    pages = replaced(1, "Item 1. Name of the thing: What the thing is, said",
                     f"Item 1. Name of the thing: What the thing is, {broken}")  # fmt: skip
    pages = {**pages, 1: [(carried if line == "plainly, and why." else line)
                          for line in pages[1]]}  # fmt: skip
    items, unverified = read(monkeypatch, pages)
    assert items[0].text == read_as
    assert unverified == ["1"]


def test_a_misprinted_label_is_passed_over_and_the_numbering_refuses_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Known gap (DESIGN.md): an item whose label is not as the recipe has it is passed over
    with the explanations; the next item's number is what refuses the reading."""
    pages = replaced(2, "Item 2. How the thing was measured and by whom, and",
                     "Item 2 How the thing was measured and by whom, and")  # fmt: skip
    with pytest.raises(RecipeError, match="item 3 is read where item 2 should be"):
        read(monkeypatch, pages)


# ------------------------------------------------------------------------------ what is refused


def test_an_item_that_reaches_a_heading_before_its_end_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = {**PAGES, 1: [line for line in PAGES[1] if line != "Explanation:"]}
    pages = {**pages, 2: [line for line in pages[2] if line != "Examples:"]}
    with pytest.raises(RecipeError, match="item 1 runs into the heading 'MIDDLE'"):
        read(monkeypatch, pages)


def test_an_item_that_reaches_another_before_its_end_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = {**PAGES, 3: [line for line in PAGES[3] if line != "Explanation:"]}
    with pytest.raises(RecipeError, match="item 2 runs into item 3 before a line that begins "
                                          "with 'Explanation:'"):  # fmt: skip
        read(monkeypatch, pages)


def test_an_item_that_runs_to_the_end_of_the_reading_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ended = [line for line in PAGES[3] if line != "The end."]
    pages = {**PAGES, 3: ended[: len(ended) - ended[::-1].index("Explanation:") - 1] + [FOOT]}
    with pytest.raises(RecipeError, match="item 3 runs into the end of the reading"):
        read(monkeypatch, pages)


@pytest.mark.parametrize(
    ("sections", "said"),
    [
        (["MIDDLE", "OPENING"], "the heading 'OPENING' is read out of the recipe's order"),
        (["OPENING", "MIDDLE", "CLOSING"], "the heading 'CLOSING' is not found"),
    ],
    ids=["order", "missing"],
)
def test_headings_out_of_order_or_not_found_are_refused(
    monkeypatch: pytest.MonkeyPatch, sections: list[str], said: str
) -> None:
    with pytest.raises(RecipeError, match=said):
        read(monkeypatch, sections=sections)


def test_a_heading_read_twice_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = replaced(3, "More words.", "MIDDLE")
    with pytest.raises(RecipeError, match="the heading 'MIDDLE' is read out of the recipe's "
                                          "order, or twice"):  # fmt: skip
        read(monkeypatch, pages)


def test_an_item_before_the_first_heading_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="item 1 stands before the first heading, 'MIDDLE'"):
        read(monkeypatch, without(1, "OPENING"), sections=["MIDDLE"])


def test_an_item_with_no_colon_after_its_name_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = replaced(3, "Item 3. Limits: What the thing cannot show.",
                     "Item 3. Limits, what the thing cannot show.")  # fmt: skip
    with pytest.raises(RecipeError, match="item 3 has no name and text either side of a colon"):
        read(monkeypatch, pages)


def test_an_item_whose_name_lost_its_colon_is_split_at_a_later_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Known gap (DESIGN.md, round 1 of #862): the name is what stands before the paragraph's
    first colon and space, so an item printed without the colon after its name is split at one
    further on, and the second reading finds the paragraph as read."""
    pages = replaced(3, "Item 3. Limits: What the thing cannot show.",
                     "Item 3. Limits what the thing cannot show: in short, little.")  # fmt: skip
    items, unverified = read(monkeypatch, pages)
    assert (items[2].topic, items[2].text) == ("Limits what the thing cannot show",
                                               "in short, little.")  # fmt: skip
    assert unverified == []


def test_a_count_other_than_the_recipes_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="3 items read, and the recipe says the checklist has 4"):
        read(monkeypatch, items=4)


@pytest.mark.parametrize(
    ("layout", "said"),
    [
        ({"start_after": "An Appendix Not Printed"}, "no line reads 'An Appendix Not Printed'"),
        ({"stop_at": "A References Line Not Printed"},
         "no line reads 'A References Line Not Printed', where the recipe stops"),
    ],
    ids=["start", "stop"],
)  # fmt: skip
def test_a_boundary_the_pages_do_not_print_is_refused(
    monkeypatch: pytest.MonkeyPatch, layout: dict, said: str
) -> None:
    with pytest.raises(RecipeError, match=said):
        read(monkeypatch, **layout)


def test_the_reading_ends_at_stop_at(monkeypatch: pytest.MonkeyPatch) -> None:
    items, _unverified = read(monkeypatch, stop_at="More words.", items=2)
    assert [item.id for item in items] == ["1", "2"]


# ------------------------------------------------------------------------------ what is checked


def test_an_item_read_in_another_order_than_the_second_reading_is_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two lines of item 2 set in another order by the second reading, as a page read in two
    columns at once would be: the item is not found there, and its number is given."""
    raw = {**PAGES, 2: [*HEAD, "Examples:", "An example of the thing. (See also Item 1.)",
                        "MIDDLE", "with what: The measures taken, each with its",
                        "Item 2. How the thing was measured and by whom, and", FOOT]}  # fmt: skip
    pages_are(monkeypatch, PAGES, raw=raw)
    items, unverified = transcribe_paragraphs(Path("x.pdf"), recipe())
    assert len(items) == 3
    assert unverified == ["2"]


def _recipe_file(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "IMAGINARY.recipe.yaml"
    path.write_text(
        "schema: manuscript-guard/recipe/1\n"
        "meta:\n  name: IMAGINARY\n  source_url: https://example.org/\n"
        "  retrieved_on: 2026-11-28\n  licence: invented for this test\n"
        "document: x.pdf\ntext_column: 0\n" + body,
        encoding="utf-8",
    )
    return path


PARAGRAPHS_RECIPE = (
    "format: pdf-paragraphs\npages: [1, 2, 3]\nstart_after: The Imaginary Appendix\n"
    "ignore: ['Imaginary Supplement for', 'an invented paper.', 'Imaginary footer line']\n"
    "label: Item\nends_at: 'Explanation:'\nsections: [OPENING, MIDDLE]\nitems: 3\n"
)


@pytest.mark.parametrize(
    ("raw", "verification"),
    [(PAGES, VERIFICATION),
     ({**PAGES, 3: [line.replace("cannot", "can") for line in PAGES[3]]},
      "1 of 3 items NOT found verbatim in the source (3)")],
    ids=["found", "not-found"],
)  # fmt: skip
def test_a_paragraphs_profile_says_what_its_reading_rests_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: dict, verification: str
) -> None:
    """The profile claims the second reading only where every item passed it, and otherwise
    says which did not, as a table's profile does."""
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "x.pdf").write_bytes(b"%PDF-1.4 not read, the pages are replaced")
    pages_are(monkeypatch, PAGES, raw=raw)
    written, count, unverified = build_profile(
        _recipe_file(tmp_path, PARAGRAPHS_RECIPE), sources, tmp_path / "out"
    )
    profile = yaml.safe_load(written.read_text(encoding="utf-8"))
    assert count == 3
    assert profile["verification"].startswith(verification)
    assert [(i["id"], i["section"], i["topic"], i["text"]) for i in profile["items"]] == ITEMS
    assert unverified == ([] if raw is PAGES else ["3"])


# ------------------------------------------------------------------------------ the recipe


@pytest.mark.parametrize(
    "key",
    ["label: Item\n", "ends_at: 'Explanation:'\n", "sections: [A]\n"],
    ids=["label", "ends_at", "sections"],
)
def test_a_paragraphs_key_in_another_format_is_still_unknown(key: str, tmp_path: Path) -> None:
    from manuscript_guard.reporting.build import load_recipe

    name = key.split(":")[0]
    # `sections` is a key of the rows reader too, under its `top-id` rule.
    rows = () if name == "sections" else ("format: pdf-rows\n",)
    for format_ in ("", "format: pdf-columns\n", *rows):
        with pytest.raises(RecipeError, match=f"unknown recipe keys: {name}"):
            load_recipe(_recipe_file(tmp_path, format_ + key))


def test_a_paragraphs_recipe_takes_its_own_keys(tmp_path: Path) -> None:
    from manuscript_guard.reporting.build import load_recipe

    _recipe, meta = load_recipe(_recipe_file(tmp_path, PARAGRAPHS_RECIPE))
    read_ = ParagraphsRecipe.from_layout("x.pdf", meta["_layout"])
    assert (read_.label, read_.ends_at, read_.sections, read_.items) == (
        "Item", "Explanation:", ("OPENING", "MIDDLE"), 3
    )
    assert read_.ignore == (*HEAD, FOOT)


@pytest.mark.parametrize(
    ("layout", "said"),
    [
        ({"label": None}, "names its `label`"),
        ({"ends_at": " "}, "names its `ends_at`"),
        ({"sections": []}, "lists its `sections` as printed"),
        ({"sections": "OPENING"}, "lists its `sections` as printed"),
        ({"items": None}, "states how many `items`"),
        # Round 2 of #862: each of these was read as given, or crashed.
        ({"items": True}, "states how many `items`"),
        ({"ignore": FOOT}, "`ignore` lists the lines to pass over"),
        ({"ignore": [FOOT, 3]}, "`ignore` lists the lines to pass over"),
        ({"pages": 7}, "`pages` lists the pages to read"),
        ({"pages": [0, 1]}, "`pages` lists the pages to read"),
        ({"start_after": ["The Imaginary Appendix"]}, "`start_after` is a line of text"),
        ({"stop_at": 5}, "`stop_at` is a line of text"),
        # Round 3 of #862: the empty values got the default, and the counts were refused late.
        ({"ignore": ""}, "`ignore` lists the lines to pass over"),
        ({"ignore": 0}, "`ignore` lists the lines to pass over"),
        ({"pages": ""}, "`pages` lists the pages to read"),
        ({"pages": 0}, "`pages` lists the pages to read"),
        ({"pages": []}, "`pages` lists the pages to read"),
        ({"items": 0}, "states how many `items`"),
        ({"items": -1}, "states how many `items`"),
    ],
    ids=["label", "ends_at", "no-sections", "sections-not-a-list", "count", "count-true",
         "ignore-one-line", "ignore-not-text", "pages-one-number", "page-zero", "start_after",
         "stop_at", "ignore-empty", "ignore-zero", "pages-empty", "pages-zero", "no-pages",
         "count-zero", "count-negative"],  # fmt: skip
)
def test_a_recipe_that_does_not_say_enough_is_refused(layout: dict, said: str) -> None:
    with pytest.raises(RecipeError, match=said):
        recipe(**layout)


def test_a_key_left_out_or_null_gets_its_default() -> None:
    read_ = recipe(pages=None, ignore=None, start_after=None, stop_at=None)
    assert (read_.pages, read_.ignore, read_.start_after, read_.stop_at) == ((1,), (), None, None)


@pytest.mark.parametrize("key", ["ignore", "start_after", "stop_at"])
def test_a_line_that_is_a_number_is_refused_until_it_is_quoted(key: str, tmp_path: Path) -> None:
    """YAML reads 043 as 35 and 1_000 as 1000, neither of them what the page prints, so the
    number is not made text: the refusal says to quote it."""
    from manuscript_guard.reporting.build import load_recipe

    kept = [line for line in PARAGRAPHS_RECIPE.splitlines() if not line.startswith(key)]

    def read_with(value: str) -> ParagraphsRecipe:
        line = f"{key}: [{value}]" if key == "ignore" else f"{key}: {value}"
        _recipe, meta = load_recipe(_recipe_file(tmp_path, "\n".join([*kept, line, ""])))
        return ParagraphsRecipe.from_layout("x.pdf", meta["_layout"])

    for number in ("043", "1_000"):
        with pytest.raises(RecipeError, match=f"`{key}` .*a line that is a number goes in quotes"):
            read_with(number)
        taken = getattr(read_with(f"'{number}'"), key)
        assert taken == ((number,) if key == "ignore" else number)


def test_the_shipped_paragraphs_recipe_states_its_count_headings_and_checksum() -> None:
    """SRQR 2014's: the digest of the copy its profile was read from and checked against, by
    hand and by a reader other than pdftotext's."""
    from manuscript_guard.paths import SHIPPED_RECIPES
    from manuscript_guard.reporting.build import load_recipe

    found = {}
    for path in sorted(SHIPPED_RECIPES.glob("*.recipe.yaml")):
        recipe_, meta = load_recipe(path)
        if meta["_layout"]["format"] == "pdf-paragraphs":
            read_ = ParagraphsRecipe.from_layout(recipe_.document, meta["_layout"])
            found[meta["name"]] = (read_.items, len(read_.sections), read_.pages[0],
                                   read_.pages[-1], len(read_.pages), meta["sha256"])  # fmt: skip
    assert found == {
        "SRQR-2014": (21, 6, 7, 42, 36,
                      "692e60aaf4e8018f268b382ca9414eda727491ef5b8632298e85df7350b023da"),
    }  # fmt: skip
