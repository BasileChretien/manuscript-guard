"""The rows reader: a checklist table in a PDF, read from where each word sits.

The pages here are written as `pdftotext -bbox` writes them, word by word with each word's
box, and the checklists on them are invented: this repository ships recipes and not checklist
text, and a page of one's own can hold the shapes a published one happens to hold once.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from manuscript_guard.reporting import RecipeError, build_profile
from manuscript_guard.reporting.rows import RowsRecipe, joined, transcribe_rows

#: The height of every invented line, in points, and the step from one line to the next.
HEIGHT = 12.0
STEP = 18.0

CENTRED_COLUMNS = {"section": 0, "id": 85, "text": 135, "blank": 480}
TOPIC_COLUMNS = {"section": 0, "text": 70, "form": 280}


def bbox(*lines: tuple[float, float, str]) -> str:
    """A page as `pdftotext -bbox` writes it: each (x, top, words) a line of words."""
    words = []
    for x, top, text in lines:
        at = x
        for word in text.split():
            escaped = word.replace("&", "&amp;").replace('"', "&quot;")
            words.append(
                f'    <word xMin="{at:.6f}" yMin="{top:.6f}" xMax="{at + 5 * len(word):.6f}" '
                f'yMax="{top + HEIGHT:.6f}">{escaped}</word>'
            )
            at += 5 * len(word) + 3
    return (
        '<!DOCTYPE html><html><head><title>t</title></head><body><doc>\n'
        '  <page width="595.000000" height="842.000000">\n'
        + "\n".join(words)
        + "\n  </page>\n</doc></body></html>\n"
    )


def centred(number: str, top: float, *text: str, x: float = 140) -> list[tuple]:
    """An item as Word sets a centred number against lines of text starting at `top`."""
    lines = [(x, top + i * STEP, line) for i, line in enumerate(text)]
    middle_line = top + (len(text) - 1) * STEP / 2
    return [*lines, (104, middle_line, number)]


def pages_are(monkeypatch: pytest.MonkeyPatch, pages: dict[int, str]) -> None:
    from manuscript_guard.reporting import columns

    monkeypatch.setattr(columns, "run_pdftotext", lambda _path, page, *_options: pages[page])


def recipe(**layout) -> RowsRecipe:
    defaults = {"rows": "centred-id", "columns": CENTRED_COLUMNS, "pages": [1]}
    return RowsRecipe.from_layout("x.pdf", {**defaults, **layout})


#: An invented table of four items under two headings, set as Word sets SAGER's: a one-line
#: item, a two-line item whose number stands between its lines, a three-line item whose number
#: shares the middle line, and a two-line item straight after it with nothing between.
TABLE_LINES = (
    (34, 50, "Item number Text Reported on"),
    (34, 70, "topic number page number"),
    (34, 100, "Opening"),
    *centred("1", 130, "The thing is named plainly"),
    (34, 160, "Middle"),
    *centred("2a", 190, "The thing is measured where it", "can be measured"),
    *centred(
        "2b", 226, "The thing is compared with the", "other thing, and the difference", "is stated"
    ),
    *centred("2c", 280, "Each measure is given with", "its unit"),
    (34, 330, "An invented footnote under the table"),
    (94, 800, "Imaginary Checklist"),
)
TABLE = bbox(*TABLE_LINES)


def read_table(monkeypatch: pytest.MonkeyPatch, page: str = TABLE, items: int = 4, **layout):
    pages_are(monkeypatch, {1: page})
    return transcribe_rows(
        Path("x.pdf"),
        recipe(
            items=items,
            start_after="topic number page number",
            stop_at="An invented footnote under the table",
            ignore=["Imaginary Checklist"],
            **layout,
        ),
    )


# ---------------------------------------------------------------- numbers centred on their text


def test_each_number_takes_the_run_of_lines_centred_on_it(monkeypatch: pytest.MonkeyPatch) -> None:
    items = read_table(monkeypatch)
    assert [(i.id, i.section, i.text) for i in items] == [
        ("1", "Opening", "The thing is named plainly"),
        ("2a", "Middle", "The thing is measured where it can be measured"),
        ("2b", "Middle",
         "The thing is compared with the other thing, and the difference is stated"),
        ("2c", "Middle", "Each measure is given with its unit"),
    ]


def test_a_row_broken_across_pages_carries_on_above_the_next_heading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Word breaks a row at the page and sets its number against the part above the break, so
    the lines at the top of the next page, above its first heading, have no number of their
    own."""
    first = bbox(
        (34, 70, "topic number page number"),
        (34, 100, "Opening"),
        *centred("1", 130, "The thing is named plainly,", "where it has a", "name of its own"),
    )
    second = bbox(
        (140, 60, "and its other names are"),
        (140, 78, "given too"),
        (34, 110, "Closing"),
        *centred("2", 140, "The thing is put away"),
    )
    pages_are(monkeypatch, {1: first, 2: second})
    items = transcribe_rows(
        Path("x.pdf"), recipe(pages=[1, 2], items=2, start_after="topic number page number")
    )
    assert items[0].text == (
        "The thing is named plainly, where it has a name of its own and its other names are "
        "given too"
    )
    assert [i.id for i in items] == ["1", "2"]


def test_an_item_whole_at_the_top_of_a_page_is_read_by_its_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where a number stands above the page's first heading, the lines there are its run and
    carry nothing on."""
    first = bbox(
        (34, 70, "topic number page number"),
        (34, 100, "Opening"),
        *centred("1", 130, "The thing is named plainly"),
    )
    second = bbox(*centred("2", 60, "The thing is weighed", "and the weight is given"))
    pages_are(monkeypatch, {1: first, 2: second})
    items = transcribe_rows(
        Path("x.pdf"), recipe(pages=[1, 2], items=2, start_after="topic number page number")
    )
    assert [(i.id, i.text) for i in items] == [
        ("1", "The thing is named plainly"),
        ("2", "The thing is weighed and the weight is given"),
    ]


def test_a_row_whose_number_fell_after_the_break_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pinned limit (DESIGN.md, Known gaps). Where Word sets a broken row's number on the part
    after the break, the part before it is a run no number is centred on, and the
    transcription stops there rather than guess which item it opens."""
    first = bbox(
        (34, 70, "topic number page number"),
        (34, 100, "Opening"),
        *centred("1", 130, "The thing is named plainly"),
        (140, 148, "The thing is weighed, and"),
    )
    second = bbox(*centred("2", 60, "the weight is given", "in grams"))
    pages_are(monkeypatch, {1: first, 2: second})
    with pytest.raises(RecipeError, match="page 1: 'The thing is weighed, and' is in no item's"):
        transcribe_rows(
            Path("x.pdf"), recipe(pages=[1, 2], items=2, start_after="topic number page number")
        )


def test_a_titled_row_carries_on_across_a_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """A row's text at the top of the next page, before any heading or title, is the row's."""
    first = bbox(
        (52, 40, "For each row, say where it is reported."),
        (52, 70, "Finding:"),
        (77, 100, "Things made"),
        (285, 100, BOX),
        (77, 112, "Say what was made, and"),
    )
    second = bbox((77, 60, "by whom."), (77, 90, "Things bought"), (285, 90, BOX),
                  (77, 102, "Name the seller."))
    pages_are(monkeypatch, {1: first, 2: second})
    settings = {
        "rows": "topics", "columns": TOPIC_COLUMNS, "pages": [1, 2], "items": 2,
        "topics": TOPICS[:2], "start_after": "For each row, say where it is reported.",
        "marker": "where reported",
    }
    items = transcribe_rows(Path("x.pdf"), RowsRecipe.from_layout("x.pdf", settings))
    assert [(i.id, i.text) for i in items] == [
        ("F1", "Say what was made, and by whom."),
        ("F2", "Name the seller."),
    ]


def test_a_line_no_number_takes_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    page = bbox(*TABLE_LINES, (140, 316, "a stray line"))
    with pytest.raises(RecipeError, match="'a stray line' is in no item's run"):
        read_table(monkeypatch, page)


def test_a_number_no_run_is_centred_on_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    page = bbox(
        (34, 70, "topic number page number"),
        (34, 100, "Opening"),
        (140, 130, "The thing is named plainly"),
        (140, 148, "and briefly"),
        (104, 160, "1"),
    )
    with pytest.raises(RecipeError, match="no run of lines is centred on item 1"):
        pages_are(monkeypatch, {1: page})
        transcribe_rows(Path("x.pdf"), recipe(items=1, start_after="topic number page number"))


def test_a_number_that_is_not_one_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="'2b.' is not an item's number"):
        read_table(monkeypatch, TABLE.replace(">2b<", ">2b.<"))


def test_a_heading_sharing_its_line_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    page = bbox(
        (34, 70, "topic number page number"),
        (34, 100, "Opening"),
        (140, 100, "The thing is named plainly"),
        (104, 100, "1"),
    )
    pages_are(monkeypatch, {1: page})
    with pytest.raises(RecipeError, match="the heading 'Opening' shares its line"):
        transcribe_rows(Path("x.pdf"), recipe(items=1, start_after="topic number page number"))


def test_a_word_in_a_blank_column_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    page = bbox(*TABLE_LINES, (500, 130, "p.4"))
    with pytest.raises(RecipeError, match="'p.4' stands in a column the recipe says is blank"):
        read_table(monkeypatch, page)


@pytest.mark.parametrize(
    ("layout", "said"),
    [
        ({"start_after": "no such line"}, "no line reads 'no such line', where the recipe starts"),
        ({"stop_at": "no such line"}, "no line reads 'no such line', where the recipe stops"),
    ],
    ids=["start", "stop"],
)
def test_a_boundary_the_page_does_not_print_is_refused(
    layout: dict, said: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages_are(monkeypatch, {1: TABLE})
    settings = {
        "items": 4,
        "start_after": "topic number page number",
        "stop_at": "An invented footnote under the table",
        "ignore": ["Imaginary Checklist"],
        **layout,
    }
    with pytest.raises(RecipeError, match=said):
        transcribe_rows(Path("x.pdf"), recipe(**settings))


def test_the_running_foot_is_read_unless_it_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """The foot starts in the number column, so read it is a number that is not one."""
    without_footnote = [line for line in TABLE_LINES if not line[2].startswith("An invented")]
    pages_are(monkeypatch, {1: bbox(*without_footnote)})
    with pytest.raises(RecipeError, match="'Imaginary' is not an item's number"):
        transcribe_rows(
            Path("x.pdf"), recipe(items=4, start_after="topic number page number")
        )


def test_a_count_other_than_the_recipes_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="4 items read, and the recipe says the checklist has 5"):
        read_table(monkeypatch, items=5)


def test_a_number_read_twice_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="item 2a is read twice"):
        read_table(monkeypatch, TABLE.replace(">2b<", ">2a<"))


# ---------------------------------------------------------------- rows found by their titles


TOPICS = [
    {"id": "F1", "topic": "Things made"},
    {"id": "F2", "topic": "Things bought"},
    {"id": "G1", "topic": "Things counted"},
]

BOX = "where reported: page or section"

FORM = bbox(
    (52, 40, "For each row, say where it is reported."),
    (52, 70, "Finding:"),
    (77, 100, "Things made"),
    (285, 100, BOX),
    (505, 100, "n/a"),
    (77, 112, "Say what was made, and by"),
    (77, 124, "whom."),
    (77, 136, "Say where it can be had."),
    (77, 160, "Things bought"),
    (285, 155, BOX),
    (285, 166, "or say none were"),
    (77, 172, "Name the seller and the step-"),
    (77, 184, "by-step order."),
    (52, 220, "Gathering"),
    (77, 240, "A paragraph the section opens with, and"),
    (77, 252, "no row's text."),
    (77, 276, "Things counted"),
    (285, 276, BOX),
    (77, 288, "Give the count and how it was made."),
    (290, 780, "2"),
)


def read_form(monkeypatch: pytest.MonkeyPatch, page: str = FORM, topics=None, **layout):
    pages_are(monkeypatch, {1: page})
    settings = {
        "rows": "topics",
        "columns": TOPIC_COLUMNS,
        "items": len(topics or TOPICS),
        "topics": topics or TOPICS,
        "start_after": "For each row, say where it is reported.",
        "marker": "where reported",
        **layout,
    }
    return transcribe_rows(Path("x.pdf"), RowsRecipe.from_layout("x.pdf", settings))


def test_each_row_runs_from_its_title_to_the_next(monkeypatch: pytest.MonkeyPatch) -> None:
    items = read_form(monkeypatch)
    assert [(i.id, i.section, i.topic, i.text) for i in items] == [
        ("F1", "Finding", "Things made",
         "Say what was made, and by whom. Say where it can be had."),
        ("F2", "Finding", "Things bought", "Name the seller and the step-by-step order."),
        ("G1", "Gathering", "Things counted", "Give the count and how it was made."),
    ]


def test_a_title_the_recipe_leaves_out_gives_the_row_above_two_boxes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without the box count, F2's lines would be written under F1, and nothing would say so."""
    with pytest.raises(RecipeError, match="F1 has 2"):
        read_form(monkeypatch, topics=[TOPICS[0], TOPICS[2]])


def test_a_first_title_left_out_leaves_a_box_under_a_heading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first row of a section left out of the recipe would be its preamble, passed over:
    its box is what says otherwise."""
    with pytest.raises(RecipeError, match="a form box stands under no item's title"):
        read_form(monkeypatch, topics=TOPICS[1:])


def test_a_title_not_printed_as_the_recipe_has_it_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    topics = [TOPICS[0], {"id": "F2", "topic": "Things purchased"}, TOPICS[2]]
    with pytest.raises(RecipeError, match="'Things purchased' \\(F2\\) is not found"):
        read_form(monkeypatch, topics=topics)


def test_titles_in_another_order_than_the_pages_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(RecipeError, match="'Things made' \\(F1\\) is not found"):
        read_form(monkeypatch, topics=[TOPICS[1], TOPICS[0], TOPICS[2]])


# ---------------------------------------------------------------- what the reading rests on


def test_a_suspended_hyphen_at_a_line_end_loses_its_space() -> None:
    """A pinned limit (DESIGN.md, Known gaps). A line that ends in a hyphen is joined to the
    next with no space, which is right for "step-" and "by-step" and wrong for a suspended
    hyphen, "Sex- and gender-based", broken after "Sex-". Neither shipped checklist breaks a
    line there; if this fails because the join changed, Known gaps is what to correct."""
    assert joined(["Name the step-", "by-step order"]) == "Name the step-by-step order"
    assert joined(["Sex-", "and gender-based analyses"]) == "Sex-and gender-based analyses"


#: The opening of what Xpdf 4.00's pdftotext writes to stderr, with an exit status of 99, when
#: asked for -bbox (Git for Windows' copy, 2026-11-12): its usage, which lists no -bbox.
_XPDF_USAGE = (
    "pdftotext version 4.00\nCopyright 1996-2017 Glyph & Cog, LLC\n"
    "Usage: pdftotext [options] <PDF-file> [<text-file>]\n"
    "  -f <int>             : first page to convert\n"
    "  -l <int>             : last page to convert\n"
    "  -layout              : maintain original physical layout\n"
    "  -table               : similar to -layout, but optimized for tables\n"
    "  -h                   : print usage information\n"
)


def _pdftotext_fails(monkeypatch: pytest.MonkeyPatch, stderr: str, status: int) -> None:
    from test_transcribe import pdftotext_runs

    pdftotext_runs(
        monkeypatch, f"import sys; sys.stderr.write({stderr!r}); sys.exit({status})"
    )


def test_a_pdftotext_without_bbox_is_refused_in_a_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Xpdf's pdftotext answers -bbox with its usage and an exit status of 99."""
    from manuscript_guard.reporting.rows import page_words

    _pdftotext_fails(monkeypatch, _XPDF_USAGE, 99)
    path = tmp_path / "x.pdf"
    path.write_bytes(b"%PDF-1.4")
    with pytest.raises(RecipeError, match="Poppler's pdftotext gives it; Xpdf's"):
        page_words(path, 3)


@pytest.mark.parametrize(
    ("stderr", "status"),
    [
        ("Syntax Error: Couldn't find trailer dictionary\n"
         "Syntax Error: Couldn't read xref table\n", 1),
        ("Command Line Error: Wrong page range given: the first page (9) can not be after "
         "the last page (5).\n", 99),
        ("Command Line Error: Incorrect password\n", 1),
    ],
    ids=["damaged", "past-the-end", "encrypted"],
)
def test_poppler_failing_on_the_document_says_why_and_not_xpdf(
    stderr: str, status: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every failure was reported as Xpdf's missing -bbox, which sent a poppler user looking for
    a pdftotext they already had. Poppler's own words, as it writes them, are carried instead."""
    from manuscript_guard.reporting.rows import page_words

    _pdftotext_fails(monkeypatch, stderr, status)
    path = tmp_path / "x.pdf"
    path.write_bytes(b"%PDF-1.4")
    with pytest.raises(RecipeError) as refused:
        page_words(path, 9)
    said = str(refused.value)
    assert stderr.splitlines()[-1].strip() in said
    assert "Xpdf" not in said


def test_a_word_left_of_the_page_is_refused_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Poppler gives a negative xMin to text that starts left of the crop box, and the first
    column starts at 0: the word fell in no column and the reader raised IndexError. It is
    refused, named, rather than put in the first column, since it is outside what the recipe's
    columns describe."""
    page = TABLE.replace(
        "</page>", '<word xMin="-1.5" yMin="130" xMax="20" yMax="142">x</word>\n</page>'
    )
    with pytest.raises(RecipeError, match=r"'x' starts at -1\.5 points, left of the first column"):
        read_table(monkeypatch, page)


def _recipe_file(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "X.recipe.yaml"
    path.write_text(
        "schema: manuscript-guard/recipe/1\n"
        "meta:\n  name: X\n  source_url: https://example.org/\n"
        "  retrieved_on: 2026-11-12\n  licence: invented for this test\n"
        "document: x.docx\ntext_column: 1\n" + body,
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    "key",
    ["marker: x\n", "columns: {text: 0}\n", "rows: topics\n", "start_after: y\n",
     "ignore: [z]\n", "topics: [{id: A, topic: B}]\n", "sections: [C]\n"],
    ids=["marker", "columns", "rows", "start_after", "ignore", "topics", "sections"],
)
def test_a_rows_key_in_another_format_is_still_unknown(key: str, tmp_path: Path) -> None:
    """The rows reader's keys were taken out of every recipe before the table reader saw them,
    so a Word-table recipe carrying one was read with it ignored, where it had been refused."""
    from manuscript_guard.reporting.build import load_recipe

    name = key.split(":")[0]
    with pytest.raises(RecipeError, match=f"unknown recipe keys: {name}"):
        load_recipe(_recipe_file(tmp_path, key))
    with pytest.raises(RecipeError, match=f"unknown recipe keys: {name}"):
        load_recipe(_recipe_file(tmp_path, "format: pdf-columns\n" + key))


def test_a_rows_recipe_takes_its_own_keys(tmp_path: Path) -> None:
    from manuscript_guard.reporting.build import load_recipe

    _recipe, meta = load_recipe(
        _recipe_file(
            tmp_path,
            "format: pdf-rows\nrows: topics\ncolumns: {text: 0, form: 280}\nmarker: x\n"
            "start_after: y\nignore: [z]\ntopics: [{id: A, topic: B}]\nitems: 1\n",
        )
    )
    layout = meta["_layout"]
    assert (layout["rows"], layout["marker"], layout["ignore"]) == ("topics", "x", ["z"])
    RowsRecipe.from_layout("x.pdf", layout)


def test_a_word_is_read_as_pdftotext_escapes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    from manuscript_guard.reporting.rows import page_words

    pages_are(monkeypatch, {1: bbox((77, 100, 'a "quoted" R&D word'))})
    assert [w.text for w in page_words(Path("x.pdf"), 1)] == ["a", '"quoted"', "R&D", "word"]


@pytest.mark.parametrize(
    ("layout", "said"),
    [
        ({"columns": {"text": 0, "margin": 40}}, "unknown column roles: margin"),
        ({"rows": "boxes"}, "`rows` is one of centred-id, top-id, topics"),
        ({"columns": {"text": 0}}, "needs the columns id, text"),
        ({"columns": {"section": 10, "id": 85, "text": 135}}, "the first starting at 0"),
        ({"topics": TOPICS}, "`topics` goes with `rows: topics`"),
        ({"items": None}, "states how many `items`"),
    ],
    ids=["role", "rule", "missing-column", "first-column", "topics", "count"],
)
def test_a_recipe_that_does_not_say_enough_is_refused(layout: dict, said: str) -> None:
    settings = {"rows": "centred-id", "columns": CENTRED_COLUMNS, "items": 4, **layout}
    with pytest.raises(RecipeError, match=said):
        RowsRecipe.from_layout("x.pdf", settings)


def test_a_rows_profile_says_what_its_reading_rests_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "x.pdf").write_bytes(b"%PDF-1.4 not read, the page is replaced")
    pages_are(monkeypatch, {1: TABLE})
    path = tmp_path / "IMAGINARY.recipe.yaml"
    path.write_text(
        "schema: manuscript-guard/recipe/1\n"
        "meta:\n  name: IMAGINARY\n  source_url: https://example.org/\n"
        "  retrieved_on: 2026-11-12\n  licence: invented for this test\n"
        "document: x.pdf\nformat: pdf-rows\nrows: centred-id\npages: [1]\n"
        "columns: {section: 0, id: 85, text: 135, blank: 480}\n"
        "start_after: topic number page number\n"
        "stop_at: An invented footnote under the table\n"
        "ignore: [Imaginary Checklist]\nitems: 4\ntext_column: 0\n",
        encoding="utf-8",
    )
    written, count, unverified = build_profile(path, sources, tmp_path / "out")
    profile = yaml.safe_load(written.read_text(encoding="utf-8"))
    assert (count, unverified) == (4, [])
    assert profile["verification"].startswith("read from where each word sits on the page")
    assert "compared with no other reading" in profile["verification"]
    assert [item["id"] for item in profile["items"]] == ["1", "2a", "2b", "2c"]


def test_the_shipped_rows_recipes_state_their_counts_and_checksums() -> None:
    from manuscript_guard.paths import SHIPPED_RECIPES
    from manuscript_guard.reporting.build import load_recipe

    coreq = "1242e5ac7ce9222a85874440de97c97b99e999dab1989a9f87e70465677c8170"
    mdar = "65b35021805f4db3c5b66e9421545cd1d682b931052b13205ebd752f0ed0dfaf"
    sager = "b8a4992f6356243504af3d77fed474ebf9549cf2d7fbb98c73bda193db52605b"
    found = {}
    for path in sorted(SHIPPED_RECIPES.glob("*.recipe.yaml")):
        recipe_, meta = load_recipe(path)
        if meta["_layout"]["format"] == "pdf-rows":
            RowsRecipe.from_layout(recipe_.document, meta["_layout"])
            found[meta["name"]] = (meta["_layout"]["items"], meta["sha256"])
    # The digests of the copies each profile was read from and checked against by hand.
    assert found == {
        "COREQ": (32, coreq),
        "MDAR": (18, mdar),
        "SAGER-2022-human": (18, sager),
        "SAGER-2022-other": (13, sager),
    }


# ---------------------------------------------------------------- a number on its row's first line


TOP_COLUMNS = {"topic": 0, "id": 165, "text": 205, "blank": 520}

#: An invented table set as Word sets COREQ's: each number on the first line of its row, its
#: topic to the left of it and its question to the right; headings in the topic column, one of
#: them in two lines; a topic longer than its question; and a row that crosses the page, under a
#: table head printed again.
TOP_FIRST = (
    (36, 30, "Imaginary table of questions"),
    (83, 60, "Topic"), (170, 60, "No."), (302, 60, "Question"),
    (36, 90, "Part one: the thing"),
    (36, 104, "and its maker"),
    (36, 118, "Making"),
    (36, 132, "Maker"), (179, 132, "1"), (212, 132, "Who made the thing?"),
    (36, 146, "Reason of the"), (179, 146, "2"), (212, 146, "Why was the thing made, and"),
    (36, 160, "maker"), (212, 160, "for whom?"),
    (36, 174, "Keeping of non-"), (179, 174, "3"), (212, 174, "Where was the thing kept?"),
    (36, 188, "things"),
    (36, 202, "Telling"),
    (36, 216, "Story"), (179, 216, "4"), (212, 216, "What was said about the"),
)  # fmt: skip
TOP_SECOND = (
    (83, 30, "Topic"), (170, 30, "No."), (302, 30, "Question"),
    (212, 60, "thing?"),
    (36, 74, "Part two"),
    (36, 88, "Ending"), (179, 88, "5"), (212, 88, "How did the thing end?"),
    (36, 120, "A closing note under the table"),
)  # fmt: skip

#: The same two pages in the file's own order, as `pdftotext -raw` gives them: row by row, a
#: topic whole before its number.
RAW_FIRST = """Imaginary table of questions
Topic No. Question
Part one: the thing
and its maker
Making
Maker 1 Who made the thing?
Reason of the
maker
2 Why was the thing made, and
for whom?
Keeping of non-
things
3 Where was the thing kept?
Telling
Story 4 What was said about the
"""
RAW_SECOND = """Topic No. Question
thing?
Part two
Ending 5 How did the thing end?
A closing note under the table
"""

TOP_SECTIONS = ["Part one: the thing and its maker", "Making", "Telling", "Part two"]
TOP_LAYOUT = {
    "rows": "top-id", "columns": TOP_COLUMNS, "pages": [1, 2], "sections": TOP_SECTIONS,
    "items": 5, "start_after": "Topic No. Question",
    "stop_at": "A closing note under the table", "ignore": ["Topic No. Question"],
}  # fmt: skip

#: A `pdf-rows` recipe of the same table, below its `meta`.
TOP_RECIPE = yaml.safe_dump(
    {"document": "x.pdf", "format": "pdf-rows", "text_column": 0, **TOP_LAYOUT}, sort_keys=False
)


def top_pages_are(
    monkeypatch: pytest.MonkeyPatch,
    first: tuple = TOP_FIRST,
    second: tuple = TOP_SECOND,
    raw: dict[int, str] | None = None,
) -> None:
    from manuscript_guard.reporting import columns

    boxes = {1: bbox(*first), 2: bbox(*second)}
    raw = raw or {1: RAW_FIRST, 2: RAW_SECOND}

    def read(_path: Path, page: int, *options: str) -> str:
        return {"-bbox": boxes, "-raw": raw}[options[0]][page]

    monkeypatch.setattr(columns, "run_pdftotext", read)


def read_top_table(
    monkeypatch: pytest.MonkeyPatch, first: tuple = TOP_FIRST, second: tuple = TOP_SECOND, **layout
) -> list:
    top_pages_are(monkeypatch, first, second)
    settings = {**TOP_LAYOUT, **layout}
    return transcribe_rows(Path("x.pdf"), RowsRecipe.from_layout("x.pdf", settings))


def without(page: tuple, words: str) -> tuple:
    """The page without its line of these words."""
    assert any(said == words for _x, _top, said in page), words
    return tuple(line for line in page if line[2] != words)


def replaced(page: tuple, words: str, by: str) -> tuple:
    """The page with its line of these words reading `by`."""
    assert any(said == words for _x, _top, said in page), words
    return tuple((x, top, by if said == words else said) for x, top, said in page)


def test_each_row_runs_from_its_number_to_the_next(monkeypatch: pytest.MonkeyPatch) -> None:
    items = read_top_table(monkeypatch)
    assert [(i.id, i.section, i.topic, i.text) for i in items] == [
        ("1", "Making", "Maker", "Who made the thing?"),
        ("2", "Making", "Reason of the maker", "Why was the thing made, and for whom?"),
        ("3", "Making", "Keeping of non-things", "Where was the thing kept?"),
        ("4", "Telling", "Story", "What was said about the thing?"),
        ("5", "Part two", "Ending", "How did the thing end?"),
    ]


def test_a_ligature_of_the_page_is_the_letters_it_draws(monkeypatch: pytest.MonkeyPatch) -> None:
    """Word sets "fi" as one glyph and pdftotext hands it over as one character: the page's
    font, not the checklist's wording. It is spelt out in an item and in a heading alike, so a
    recipe writes a heading as it is read."""
    ligature = "\N{LATIN SMALL LIGATURE FI}"
    items = read_top_table(
        monkeypatch,
        first=replaced(TOP_FIRST, "Who made the thing?", f"Who {ligature}rst made the thing?"),
        second=replaced(TOP_SECOND, "Part two", f"Part two, {ligature}nal"),
        sections=[*TOP_SECTIONS[:3], "Part two, final"],
    )
    assert (items[0].text, items[4].section) == ("Who first made the thing?", "Part two, final")


@pytest.mark.parametrize(
    ("sections", "said"),
    [
        ([*TOP_SECTIONS, "Part three"], "the heading 'Part three' is not found"),
        (["Part one: the thing and the maker", *TOP_SECTIONS[1:]],
         "page 1: 'Part one: the thing' stands in no item's row"),
        ([TOP_SECTIONS[0], "Telling", "Making", "Part two"],
         "page 1: 'Making' stands in no item's row"),
        ([*TOP_SECTIONS[:2], "Story", "Part two"], "the heading 'Story' is not found"),
    ],
    ids=["one-too-many", "misread", "out-of-order", "a-topic-for-a-heading"],
)  # fmt: skip
def test_headings_other_than_the_pages_are_refused(
    sections: list[str], said: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(RecipeError, match=said):
        read_top_table(monkeypatch, sections=sections)


def test_an_item_before_the_first_heading_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    first = tuple(line for line in TOP_FIRST if line[1] not in (90, 104, 118))
    with pytest.raises(RecipeError, match="page 1: item 1 stands before the first heading"):
        read_top_table(monkeypatch, first=first)


@pytest.mark.parametrize("missing", ["Maker", "Who made the thing?"], ids=["topic", "question"])
def test_a_number_alone_on_one_side_is_refused(
    missing: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The number stands on the first line of its row, so a topic and a question begin there: a
    number centred against its text, as SAGER's are, is not read by this rule."""
    with pytest.raises(RecipeError, match="page 1: item 1's first line has no topic or no text"):
        read_top_table(monkeypatch, first=without(TOP_FIRST, missing))


def test_a_number_that_is_not_whole_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="page 1: '2a' is not an item's number"):
        read_top_table(monkeypatch, first=replaced(TOP_FIRST, "2", "2a"))


def test_a_row_under_a_heading_with_no_number_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="page 1: 'Story What was said about the' stands in no"):
        read_top_table(monkeypatch, first=without(TOP_FIRST, "4"))


def test_a_number_lost_from_a_later_row_is_refused_by_the_numbering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The row is read on into the one above it; the next number is what refuses the reading,
    or the count for the last."""
    with pytest.raises(RecipeError, match="item 3 is read where item 2 should be"):
        read_top_table(monkeypatch, first=without(TOP_FIRST, "2"))
    last = (*TOP_SECOND[:-1], (36, 102, "After"), (212, 102, "And then?"), TOP_SECOND[-1])
    with pytest.raises(RecipeError, match="5 items read, and the recipe says the checklist has 6"):
        read_top_table(monkeypatch, second=last, items=6)


def test_a_table_head_not_ignored_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RecipeError, match="page 2: 'No.' is not an item's number"):
        read_top_table(monkeypatch, ignore=[])


def test_a_filled_in_copy_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The last column is for the answers: a word there is somebody's, not the checklist's."""
    with pytest.raises(RecipeError, match="'p.4' stands in a column the recipe says is blank"):
        read_top_table(monkeypatch, first=(*TOP_FIRST, (530, 132, "p.4")))


# -- the second reading


def _top_profile(tmp_path: Path, recipe_text: str = TOP_RECIPE) -> tuple[dict, list[str]]:
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "x.pdf").write_bytes(b"%PDF-1.4 not read, the pages are replaced")
    path = tmp_path / "IMAGINARY.recipe.yaml"
    path.write_text(
        "schema: manuscript-guard/recipe/1\n"
        "meta:\n  name: IMAGINARY\n  source_url: https://example.org/\n"
        "  retrieved_on: 2026-11-29\n  licence: invented for this test\n" + recipe_text,
        encoding="utf-8",
    )
    written, _count, unverified = build_profile(path, sources, tmp_path / "out")
    return yaml.safe_load(written.read_text(encoding="utf-8")), unverified


def test_a_top_id_profile_says_both_readings_agree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    top_pages_are(monkeypatch)
    profile, unverified = _top_profile(tmp_path)
    assert unverified == []
    said = "found together in the same pages read in the file's own order"
    assert said in profile["verification"]
    assert [item["id"] for item in profile["items"]] == ["1", "2", "3", "4", "5"]


@pytest.mark.parametrize(
    ("page", "old", "new", "named"),
    [
        (1, "Maker 1 Who", "Maker Who", "1"),
        (1, "Story 4 What was said", "Story 4 What was told", "4"),
        (2, "Ending 5", "Closing 5", "5"),
        (1, "2 Why was the thing made, and\nfor whom?", "2 Where was the thing kept?", "2"),
    ],
    ids=["number", "text", "topic", "another-rows-text"],
)
def test_an_item_the_second_reading_does_not_hold_is_named(
    page: int, old: str, new: str, named: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = {1: RAW_FIRST, 2: RAW_SECOND}
    assert old in raw[page]
    raw[page] = raw[page].replace(old, new)
    top_pages_are(monkeypatch, raw=raw)
    profile, unverified = _top_profile(tmp_path)
    assert unverified == [named]
    said = f"1 of 5 items NOT found verbatim in the source ({named})"
    assert profile["verification"].startswith(said)


def test_a_heading_the_recipe_leaves_out_is_named_by_the_second_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A heading the recipe does not list, after an item, reads as more of that item's topic.
    In the file's own order a topic stands whole before its number, and a heading after the
    text, so the item is not found there and the profile says so."""
    top_pages_are(monkeypatch)
    left_out = yaml.safe_load(TOP_RECIPE)
    left_out["sections"].remove("Telling")
    profile, unverified = _top_profile(tmp_path, yaml.safe_dump(left_out, sort_keys=False))
    assert profile["items"][2]["topic"] == "Keeping of non-things Telling"
    assert unverified == ["3"]
    assert "treat this profile as unverified" in profile["verification"]


def test_a_suspended_hyphen_loses_its_space_in_both_readings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pinned limit (DESIGN.md, Known gaps): both readings join the line as the rows reader
    joins it, so the second does not name the item."""
    first = replaced(TOP_FIRST, "Keeping of non-", "Sex-")
    first = replaced(first, "things", "and gender-based keeping")
    raw = RAW_FIRST.replace("Keeping of non-\nthings", "Sex-\nand gender-based keeping")
    top_pages_are(monkeypatch, first=first, raw={1: raw, 2: RAW_SECOND})
    profile, unverified = _top_profile(tmp_path)
    assert profile["items"][2]["topic"] == "Sex-and gender-based keeping"
    assert unverified == []


def test_a_foot_in_the_questions_column_is_read_into_the_item_unless_it_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pinned limit (DESIGN.md, Known gaps): the file sets the foot where the page does, at
    the end of the item, so the second reading holds it too."""
    first = (*TOP_FIRST, (212, 800, "Imaginary foot"))
    top_pages_are(monkeypatch, first=first, raw={1: RAW_FIRST + "Imaginary foot\n", 2: RAW_SECOND})
    profile, unverified = _top_profile(tmp_path)
    assert profile["items"][3]["text"] == "What was said about the Imaginary foot thing?"
    assert unverified == []
    ignored = yaml.safe_load(TOP_RECIPE)
    ignored["ignore"].append("Imaginary  foot")  # white space is folded, as on the page
    (tmp_path / "again").mkdir()
    profile, unverified = _top_profile(tmp_path / "again", yaml.safe_dump(ignored))
    assert profile["items"][3]["text"] == "What was said about the thing?"
    assert unverified == []


@pytest.mark.parametrize(
    "layout",
    [
        {"ignore": ["Topic No. Question", "thing?"]},
        {"pages": [1], "items": 4, "stop_at": None, "sections": TOP_SECTIONS[:3]},
    ],
    ids=["ignored", "page-left-out"],
)
def test_an_item_whose_end_the_recipe_leaves_out_is_found_all_the_same(
    layout: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pinned limit (DESIGN.md, Known gaps). The second reading looks for an item from its
    topic on and does not ask what follows it: a line of its own that `ignore` holds is taken
    out of both readings, and a page `pages` leaves out is in neither."""
    top_pages_are(monkeypatch)
    wrong = {**yaml.safe_load(TOP_RECIPE), **layout}
    profile, unverified = _top_profile(tmp_path, yaml.safe_dump(wrong, sort_keys=False))
    assert profile["items"][3]["text"] == "What was said about the"
    assert unverified == []


def test_a_topic_broken_over_a_page_is_read_and_named_as_not_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pinned limit (DESIGN.md, Known gaps): the file sets the rest of the topic after the
    first part of the text, so the item, read right, is said to be unverified."""
    first = replaced(TOP_FIRST, "Story", "Story of")
    second = (*TOP_SECOND[:3], (36, 60, "telling"), *TOP_SECOND[3:])
    raw = {1: RAW_FIRST.replace("Story 4", "Story of 4"),
           2: RAW_SECOND.replace("thing?\nPart", "telling\nthing?\nPart")}  # fmt: skip
    top_pages_are(monkeypatch, first=first, second=second, raw=raw)
    profile, unverified = _top_profile(tmp_path)
    assert profile["items"][3]["topic"] == "Story of telling"
    assert profile["items"][3]["text"] == "What was said about the thing?"
    assert unverified == ["4"]


# -- the recipe


@pytest.mark.parametrize(
    ("layout", "said"),
    [
        ({"columns": {"id": 0, "text": 205}}, "needs the columns id, text, topic"),
        ({"columns": {**TOP_COLUMNS, "section": 10}}, "`section` and `form` columns go with"),
        # Round 1 of #873: words in a column nothing reads were dropped from their item.
        ({"columns": {**TOP_COLUMNS, "form": 330}}, "`section` and `form` columns go with"),
        ({"columns": {**TOP_COLUMNS, "topic": "left"}}, "each of `columns` starts at a number"),
        ({"columns": {**TOP_COLUMNS, "text": None}}, "each of `columns` starts at a number"),
        ({"columns": {**TOP_COLUMNS, "text": True}}, "each of `columns` starts at a number"),
        ({"topics": 3}, "each of `topics` is a mapping"),
        ({"sections": None}, "lists its `sections` as printed"),
        ({"sections": []}, "lists its `sections` as printed"),
        ({"sections": "Part one"}, "lists its `sections` as printed"),
        ({"sections": ["Part one", 2]}, "lists its `sections` as printed"),
        ({"ignore": "Topic No. Question"}, "`ignore` lists the lines to pass over"),
        ({"ignore": [43]}, "`ignore` lists the lines to pass over"),
        ({"start_after": 5}, "`start_after` is a line of text"),
        ({"stop_at": ["A closing note"]}, "`stop_at` is a line of text"),
        ({"pages": 1}, "`pages` lists the pages to read"),
        ({"pages": [0, 1]}, "`pages` lists the pages to read"),
        ({"pages": []}, "`pages` lists the pages to read"),
        ({"items": None}, "states how many `items`"),
        ({"items": 0}, "states how many `items`"),
        ({"topics": TOPICS}, "`topics` goes with `rows: topics`"),
        ({"marker": "where reported", "columns": {**TOP_COLUMNS, "form": 515}},
         "`marker` goes with `rows: topics`"),
    ],
    ids=["no-topic-column", "section-column", "form-column", "column-a-word", "column-null",
         "column-true", "topics-a-number", "no-sections", "empty-sections",
         "sections-one-line", "sections-not-text", "ignore-one-line", "ignore-not-text",
         "start_after", "stop_at",
         "pages-one-number", "page-zero", "no-pages", "count", "count-zero", "topics", "marker"],
)  # fmt: skip
def test_a_top_id_recipe_that_does_not_say_enough_is_refused(layout: dict, said: str) -> None:
    with pytest.raises(RecipeError, match=said):
        RowsRecipe.from_layout("x.pdf", {**TOP_LAYOUT, **layout})


def test_a_top_id_key_left_out_or_null_gets_its_default() -> None:
    bare = {**TOP_LAYOUT, "pages": None, "ignore": None, "start_after": None, "stop_at": None}
    read = RowsRecipe.from_layout("x.pdf", bare)
    assert (read.pages, read.ignore, read.start_after, read.stop_at) == ((1,), (), None, None)


@pytest.mark.parametrize(
    "layout",
    [{"sections": ["Opening"]}, {"columns": {**CENTRED_COLUMNS, "topic": 60}}],
    ids=["sections", "topic-column"],
)
def test_the_top_id_keys_go_with_no_other_rule(layout: dict) -> None:
    settings = {"rows": "centred-id", "columns": CENTRED_COLUMNS, "items": 4, **layout}
    with pytest.raises(RecipeError, match="go with `rows: top-id`"):
        RowsRecipe.from_layout("x.pdf", settings)


def test_the_shipped_coreq_recipe_states_its_headings() -> None:
    """COREQ's three domains and the eight headings under them. Its count and the digest of the
    copy its profile was read from are held with the other rows recipes'."""
    from manuscript_guard.paths import SHIPPED_RECIPES
    from manuscript_guard.reporting.build import load_recipe

    recipe_, meta = load_recipe(SHIPPED_RECIPES / "COREQ.recipe.yaml")
    read = RowsRecipe.from_layout(recipe_.document, meta["_layout"])
    assert (read.rows, read.pages, len(read.sections), read.items) == ("top-id", (1, 2), 11, 32)
    assert meta["download_url"] and meta["read_from"]


# ---------------------------------------------------------------- the published documents


SOURCES = os.environ.get("MANUSCRIPT_GUARD_CHECKLIST_SOURCES")


@pytest.mark.skipif(
    not SOURCES, reason="MANUSCRIPT_GUARD_CHECKLIST_SOURCES names no folder of checklists"
)
def test_every_shipped_recipe_whose_document_is_at_hand_transcribes(tmp_path: Path) -> None:
    """With MANUSCRIPT_GUARD_CHECKLIST_SOURCES naming a folder of the published documents, as
    `fetch` saves them, every shipped recipe whose document is there transcribes, to the count
    it states where it states one, with no item unverified. The documents are not in the
    repository, so in CI this is skipped."""
    from manuscript_guard.paths import SHIPPED_RECIPES
    from manuscript_guard.reporting.build import load_recipe

    folder = Path(SOURCES or "")
    read = []
    for path in sorted(SHIPPED_RECIPES.glob("*.recipe.yaml")):
        recipe_, meta = load_recipe(path)
        if not (folder / recipe_.document).exists():
            continue
        _written, count, unverified = build_profile(path, folder, tmp_path)
        assert unverified == [], path.name
        stated = meta["_layout"].get("items")
        assert count == stated if stated else count > 0, path.name
        read.append(path.name)
    assert read, f"no shipped recipe's document is in {folder}"
