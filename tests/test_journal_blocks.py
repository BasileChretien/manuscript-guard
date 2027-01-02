"""A person's word on the boxes beside the abstract, the graphical abstract and the files of the
figures (R11's fourth part).

Each is a rule like any other, confirmed with the sentence of the page it is from. What is of its
own here: a box and the resolution of the figures are typed a field at a time, a whole block may be
said not to be on the pages, and a width in centimetres or inches is that of the profile's
millimetres.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

import pytest
from test_journal_confirm import (
    EXAMPLE,
    PAGE,
    PROFILE,
    SAYS,
    TODAY,
    WHO,
    _change,
    _held,
    _one_day,
    _rule,
    _run,
    _text,
)

from manuscript_guard import journal_blocks, journal_rules
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import load_schema, validate
from manuscript_guard.gates import check_journal
from manuscript_guard.gates.journal_confirmed import check_rules_confirmed
from manuscript_guard.gates.journal_quotes import page_digest, says_number

__all__ = ["_one_day"]  # a fixture, which every test here uses

HIGHLIGHTS = "Every paper has three to five highlights, each of at most 85 characters"
PHOTOGRAPHS = "Photographs need 300 dpi, mixed art 600 and line art 1,200"


@pytest.fixture
def begun(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A paper whose journal has a page and a profile with no rule in it."""
    root, saved = tmp_path / "paper", tmp_path / "says.txt"
    root.mkdir()
    for name in ("paper.yaml", "authors.yaml"):
        shutil.copy2(EXAMPLE / name, root / name)
    saved.write_text(SAYS, encoding="utf-8")
    assert main(["journal", str(root), "--begin", "demo-journal", "--name", "A journal", "--url",
                 "https://example.invalid/brief", "--store", str(saved)]) == 0  # fmt: skip
    capsys.readouterr()
    return root


def _confirm(root: Path, capsys, key: str, quote: str, *typed: str, ends: int = 0) -> dict:
    values = [word for one in typed for word in ("--value", one)]
    return _run(root, capsys, "--confirm", key, *values, "--quote", quote, "--as", WHO, ends=ends)


def _codes(root: Path) -> list[str]:
    return [one.code for one in check_journal(load_project(root)[0]).findings
            if one.code.startswith(("journal-quote", "journal-limit", "journal-rule"))]  # fmt: skip


def test_the_list_is_that_of_the_schema() -> None:
    """Each line of the graphical abstract and of the figures' files that a profile may have, but
    for where they were read and the figures of the supplement."""
    properties = load_schema("journal")["properties"]
    for block, apart in (("graphical_abstract", {"page_file", "page_sha256", "source_url",
                                                 "retrieved_on"}),
                         ("figures", {"source_url", "read_on", "confirmed", "supplementary"})):
        names = [key.partition(".")[2] for key in journal_blocks.KEYS[block]]
        assert len(names) == len(set(names))
        assert set(names) == set(properties[block]["properties"]) - apart
    assert all(key in journal_rules.ASKED for keys in journal_blocks.KEYS.values() for key in keys)


# ------------------------------------------------------------------- a field at a time


def test_a_field_that_is_not_typed_stays_and_one_typed_empty_is_taken_out(begun, capsys) -> None:
    _confirm(begun, capsys, "boxes.highlights", HIGHLIGHTS, "items_min=3", "items_max=5",
             "required=yes")  # fmt: skip
    said = _confirm(begun, capsys, "boxes.highlights", HIGHLIGHTS, "item_max_chars=85",
                    "required=", "heading=Key highlights (up to 5)")  # fmt: skip
    assert _rule(said, "boxes.highlights")["value"] == {
        "id": "highlights", "heading": r"^Key highlights \(up to 5\)$", "items_min": 3,
        "items_max": 5, "item_max_chars": 85}  # fmt: skip
    _confirm(begun, capsys, "figures.min_dpi", PHOTOGRAPHS, "halftone=300")
    said = _confirm(begun, capsys, "figures.min_dpi", PHOTOGRAPHS, "line_art=1200")
    assert _rule(said, "figures.min_dpi")["value"] == {"halftone": 300, "line_art": 1200}


def test_where_a_box_was_read_and_how_latex_writes_it_are_not_the_person_s_word(
    begun, capsys
) -> None:
    """They stay as the rule is written again, and a change of them leaves it confirmed."""
    _confirm(begun, capsys, "boxes.highlights", HIGHLIGHTS, "items_max=5")
    _change(begun, ("    items_max: 5\n", "    items_max: 5\n    environment: points  # ours\n"))
    said = _run(begun, capsys)
    assert _rule(said, "boxes.highlights")["state"] == "confirmed"
    assert "environment" not in _rule(said, "boxes.highlights")["value"]
    said = _confirm(begun, capsys, "boxes.highlights", HIGHLIGHTS, "item_max_chars=85")
    assert _rule(said, "boxes.highlights")["state"] == "confirmed"
    assert _held(begun)["boxes"] == [{"id": "highlights", "heading": "^highlights$", "items_max": 5,
                                      "environment": "points", "item_max_chars": 85}]  # fmt: skip
    assert "# ours" in _text(begun)


def test_a_box_on_a_page_of_its_own_is_held_to_that_page(begun, capsys) -> None:
    own = "profiles/journals/sources/highlights.txt"
    (begun / own).write_text("Give four highlights at most.\n", encoding="utf-8")
    with (begun / PROFILE).open("ab") as out:
        out.write(f"boxes:\n  - id: highlights\n    heading: '^highlights$'\n    page_file: {own}\n"
                  f"    page_sha256: {page_digest('Give four highlights at most.')}\n"
                  .encode())  # fmt: skip
    said = _confirm(begun, capsys, "boxes.highlights", HIGHLIGHTS, "items_max=5", ends=2)
    assert "on none of the stored pages" in said["error"]["says"]
    _confirm(begun, capsys, "boxes.highlights", "Give four highlights at most", "items_max=4")
    assert _held(begun)["boxes"][0]["page_file"] == own and _codes(begun) == []


@pytest.mark.parametrize(
    ("key", "typed", "says"),
    [
        ("boxes.highlights", ("5",), "takes heading=, "),
        ("boxes.highlights", ("items=5",), "'items=5' is none of them"),
        ("boxes.highlights", ("page_file=x.txt",), "is none of them"),
        ("boxes.highlights", ("items_max=a few",), "items_max is a whole number from 1"),
        ("boxes.highlights", ("items_max=0",), "items_max is a whole number from 1"),
        ("boxes.highlights", ("items_max=4.5",), "items_max is a whole number from 1"),
        ("boxes.highlights", ("items_min=6", "items_max=5"), "an items_min of 6"),
        ("boxes.highlights", ("required=perhaps",), "required is yes or no"),
        ("boxes.highlights", ("heading=",), "needs a heading"),
        ("boxes.highlights", ("heading=^(key$",), "is no regular expression"),
        ("boxes.highlights", ("file=apart",), "file is one of "),
        ("figures.min_dpi", ("300",), "takes halftone=, combination=, line_art= each"),
        ("figures.min_dpi", ("halftone=",), "is left with no value"),
        ("figures.formats", ("bitmap",), "figures.formats is one of "),
        ("figures.formats", ("tiff", "TIFF"), "one value twice"),
        ("figures.widths_mm", ("85", "wide"), "a number above 0"),
        ("figures.min_line_pt", ("0",), "a number above 0"),
        ("figures.max_dpi", ("600", "1200"), "takes one --value, and 2 were given"),
        ("figures.print", ("sepia",), "is one of colour, greyscale"),
        ("graphical_abstract.aspect_ratio", ("square",), "a width to a height, such as 16:9"),
        ("graphical_abstract.required", ("maybe",), "is yes or no"),
    ],
)
def test_what_is_no_value_of_the_rule_is_refused_with_what_it_takes(
    begun, capsys, key: str, typed: tuple[str, ...], says: str
) -> None:
    before = _text(begun)
    said = _confirm(begun, capsys, key, "Nothing goes over 2,400 dpi", *typed, ends=2)
    assert said["error"]["code"] == "value" and says in said["error"]["says"]
    assert _text(begun) == before


@pytest.mark.parametrize(
    "key",
    ["boxes.cover-image", "figures.supplementary", "figures.source_url", "boxes", "figures"],
)
def test_what_is_no_rule_of_the_list_is_not_confirmed(begun, capsys, key: str) -> None:
    said = _confirm(begun, capsys, key, "Nothing goes over 2,400 dpi", "x=1", ends=2)
    assert said["error"]["code"] == "rule"


# --------------------------------------------------------- a number the words do not say


@pytest.mark.parametrize(
    ("key", "typed", "quote", "says"),
    [
        ("boxes.highlights", ("items_max=6",), HIGHLIGHTS, "items_max is 6"),
        ("figures.min_dpi", ("halftone=300", "line_art=1000"), PHOTOGRAPHS, "line_art is 1000"),
        ("figures.widths_mm", ("85", "180"), "A figure is 8.5 cm or 17.5 cm wide", "is 180"),
        ("graphical_abstract.max_file_mb", ("25",), "in 2.5 MB at most", "is 25"),
        ("graphical_abstract.aspect_ratio", ("9:16",), "its sides are as 16:9", "is 9:16"),
    ],
)
def test_a_number_the_words_do_not_state_is_refused(
    begun, capsys, key: str, typed: tuple[str, ...], quote: str, says: str
) -> None:
    said = _confirm(begun, capsys, key, quote, *typed, ends=2)
    assert said["error"]["code"] == "quote" and says in said["error"]["says"]


@pytest.mark.parametrize(
    ("key", "quote", "value", "states"),
    [
        ("figures.widths_mm", "one column, 8.9 cm", 89, True),
        ("figures.widths_mm", "one column, 8,9 cm", 89, True),
        ("figures.widths_mm", "8.9 or 18.2 centimetres", 89, True),
        ("figures.widths_mm", "3.5 inches for one column", 89, True),
        ("figures.widths_mm", "3.5-7 inches wide", 178, True),
        ("figures.widths_mm", "a 7-inch figure", 178, True),
        ("figures.widths_mm", "3.5in each", 89, True),
        ("figures.widths_mm", "up to 7 in each row", 178, False),
        ("figures.widths_mm", "3.5 inches for one column", 85, False),
        ("figures.widths_mm", "as figure 3 in the text shows", 76, False),
        ("figures.widths_mm", "8.9 points", 89, False),
        ("figures.max_height_mm", "no higher than 23 cm", 230, True),
        ("figures.max_file_mb", "500 KB at most", 0.5, True),
        ("graphical_abstract.max_file_mb", "500 kB at most", 0.5, True),
        ("figures.max_file_mb", "no more than 1 GB", 1000, True),
        ("figures.max_file_mb", "500 KB at most", 5, False),
        # A number in another unit is not one of the rule's until it is converted.
        ("figures.widths_mm", "one column is 8.9 cm wide", 8.9, False),
        ("figures.widths_mm", "7 inches wide", 7, False),
        ("figures.widths_mm", "7 in wide", 7, False),
        ("figures.widths_mm", "one column 90 mm, two columns 19 cm", 19, False),
        ("figures.widths_mm", "one column 90 mm, two columns 19 cm", 190, True),
        ("figures.widths_mm", "one column 90 mm, two columns 19 cm", 90, True),
        ("figures.widths_mm", "89 mm (3.5 inches)", 89, True),
        ("figures.widths_mm", "1,050 pixels wide", 1050, False),
        ("figures.widths_mm", "at 300 d.p.i. or more", 300, False),
        ("figures.widths_mm", "100% of the column", 100, False),
        ("figures.widths_mm", "252 points wide", 252, False),
        ("figures.widths_mm", "252 points wide", 89, True),
        ("figures.widths_mm", "one column is 21 picas", 21, False),
        ("figures.widths_mm", "one column is 21 picas", 89, True),
        ("figures.max_height_mm", "up to 9.5 inches tall", 9.5, False),
        ("figures.max_file_mb", "500 KB at most", 500, False),
        ("graphical_abstract.max_file_mb", "500 KB at most", 500, False),
        ("figures.max_file_mb", "files of 300 KB to 20 MB", 20, True),
        ("figures.min_line_pt", "lines at least 0.25 mm thick", 0.25, False),
        ("figures.min_line_pt", "lines at least 0.25 mm thick", 0.7, True),
        ("figures.min_line_pt", "lines of 0.5 pt (0.18 mm)", 0.5, True),
        ("figures.min_text_pt", "letters at least 2 mm high", 2, False),
        ("figures.min_text_pt", "at least 7 in Arial", 7, True),
        ("figures.min_dpi", "118 dots per cm", 118, False),
        ("figures.min_dpi", "118 dots per cm", 300, True),
        ("figures.min_dpi", "300 pixels per inch", 300, True),
        ("graphical_abstract.width_px", "13 cm wide", 13, False),
        ("graphical_abstract.width_px", "300 pixels per inch", 300, False),
        ("graphical_abstract.width_px", "1,328 x 531 pixels (13 x 5 cm)", 1328, True),
        # The ways a page writes a number before its unit.
        ("figures.max_file_mb", "10,000 KB at most", 10, True),
        ("figures.max_file_mb", "10 000 KB at most", 10, True),
        ("figures.widths_mm", "18 \u00d7 23 cm", 180, True),
        ("figures.widths_mm", "3 1/2 inches", 89, True),
        ("figures.widths_mm", "3-1/2 inches", 89, True),
        ("figures.widths_mm", "3\u00bd inches", 89, True),
        ("figures.widths_mm", "3 \u00bd inches", 89, True),
        ("figures.widths_mm", "3 1/2 inches", 51, False),
        ("figures.widths_mm", "maximum width (cm): 8.9", 89, True),
        ("figures.widths_mm", "maximum width (cm): 8.9", 8.9, False),
        ("figures.widths_mm", "widths in cm: 8.9, 18.3", 183, True),
        ("figures.widths_mm", "the width (mm): 89", 89, True),
        ("figures.widths_mm", "one column (3.5 inches): 89 mm", 89, True),
        ("figures.min_dpi", "submit figures in: 300 dpi", 300, True),
        ("figures.min_dpi", "its pixels per inch: 300", 300, True),
        ("figures.min_dpi", "its dots per cm: 118", 300, True),
        ("figures.widths_mm", "its width in %: 50", 50, False),
        ("figures.widths_mm", "a 3.5-in column", 3.5, False),
        ("figures.widths_mm", "a 3.5-in column", 89, True),
        # An "in" that may be inches or a word is read both ways.
        ("figures.widths_mm", "3.5 in single columns", 89, True),
        ("figures.widths_mm", "supply 89 in TIFF format", 89, True),
        # Another rule's number has the profile's unit alone.
        ("limits.figures", "8.9 cm", 89, False),
    ],
)
def test_a_length_or_a_size_may_be_given_in_another_unit(
    key: str, quote: str, value: float, states: bool
) -> None:
    assert says_number(key, quote, value) is states


@pytest.mark.parametrize("row", ["100 200 300 400 ", "1 2 3 ", "10, 20 to 40 x ", "1/2 3/4 "])
def test_a_long_row_of_numbers_is_read_in_no_time(row: str) -> None:
    started = time.perf_counter()
    assert not says_number("figures.widths_mm", row * 200, 77)
    assert time.perf_counter() - started < 5


@pytest.mark.parametrize(
    ("key", "typed", "value"),
    [
        ("figures.max_file_mb", "0.500", 0.5),
        ("figures.min_line_pt", "0,250", 0.25),
        ("figures.max_file_mb", "1,500", 1500),
        ("graphical_abstract.width_px", "1,328", 1328),
    ],
)
def test_a_number_typed_with_a_zero_before_it_has_no_thousands(
    key: str, typed: str, value: float
) -> None:
    assert journal_blocks.value_of(key, [typed]) == value


# -------------------------------------------------------------- the figures' files


def test_the_first_rule_of_the_figures_files_says_where_they_were_read(begun, capsys) -> None:
    guide = begun / "guide.txt"
    guide.write_text("Artwork\nSend each figure as an EPS file.\n", encoding="utf-8")
    assert main(["journal", str(begun), "--add", str(guide), "--url",
                 "https://example.invalid/artwork"]) == 0  # fmt: skip
    _confirm(begun, capsys, "figures.formats", "Send each figure as an EPS file", "eps")
    first = {"source_url": "https://example.invalid/artwork", "read_on": TODAY, "confirmed": True}
    assert _held(begun)["figures"] == {**first, "formats": ["eps"]}
    _confirm(begun, capsys, "figures.max_dpi", "Nothing goes over 2,400 dpi", "2400")
    assert _held(begun)["figures"] == {**first, "formats": ["eps"], "max_dpi": 2400}


def test_an_artwork_rule_may_be_quoted_and_is_then_held_to_its_words(begun, capsys) -> None:
    """One that is not quoted is not warned of, as before: the block says where it was read."""
    with (begun / PROFILE).open("ab") as out:
        out.write(b"figures:\n  source_url: https://example.invalid/a\n  read_on: 2026-08-03\n"
                  b"  confirmed: true\n  max_dpi: 2400\n  widths_mm: [85, 175]\n")  # fmt: skip
    assert _codes(begun) == []
    with (begun / PROFILE).open("ab") as out:
        out.write(b"quotes:\n  figures.max_dpi: Nothing goes over 2,400 dpi\n"
                  b"  figures.widths_mm: A figure is 8.5 cm or 17.5 cm wide\n")  # fmt: skip
    assert _codes(begun) == []
    _change(begun, ("[85, 175]", "[85, 180]"))
    assert _codes(begun) == ["journal-limit-not-in-quote"]
    _change(begun, ("[85, 180]", "[85, 175]"), ("  max_dpi: 2400\n", ""))
    assert _codes(begun) == ["journal-quote-names-no-rule"]


def test_the_rules_an_agent_filled_of_the_blocks_are_unconfirmed_and_in_g4_s_note(
    begun, capsys
) -> None:
    with (begun / PROFILE).open("ab") as out:
        out.write(b"figures:\n  source_url: https://example.invalid/a\n  read_on: 2026-08-03\n"
                  b"  confirmed: true\n  max_dpi: 2400\n"
                  b"boxes:\n  - {id: highlights, heading: '^highlights$'}\n"
                  b"  - {id: cover-image, heading: '^cover$'}\n"
                  b"graphical_abstract: {required: true}\n")  # fmt: skip
    said = _run(begun, capsys)
    shown = [one["rule"] for one in said["rules"] if one["state"] == "unconfirmed"]
    assert sorted(shown) == ["boxes.highlights", "figures.max_dpi", "graphical_abstract.required"]
    assert _rule(said, "boxes.cover-image")["asked"] is False
    (found,) = check_rules_confirmed(load_project(begun)[0], "drafting").findings
    assert all(key in str(found.message) for key in shown) and "3 rule(s)" in str(found.message)


# ------------------------------------------------------------------- a whole block


@pytest.mark.parametrize("block", sorted(journal_blocks.KEYS))
def test_none_is_said_of_a_whole_block_and_of_each_of_its_rules(begun, capsys, block) -> None:
    said = _run(begun, capsys, "--no-rule", block, "--as", WHO)
    rules = [_rule(said, key) for key in journal_blocks.KEYS[block]]
    assert {one["state"] for one in rules} == {"none"}
    assert rules[0]["person"] == {"says": "none", "by": WHO, "on": TODAY, "stands": True,
                                  "of": block}  # fmt: skip
    assert set(_held(begun)["no_rule"]) == {block} and validate(said, "journal-rules", begun).ok
    others = [one for one in said["rules"] if one["asked"] and one not in rules]
    assert {one["state"] for one in others} == {"open"}
    said = _run(begun, capsys, "--take-out", block)
    assert {one["state"] for one in said["rules"]} == {"open"} and "no_rule" not in _held(begun)


def test_a_rule_found_later_takes_the_block_s_word_away(begun, capsys) -> None:
    _run(begun, capsys, "--no-rule", "graphical_abstract", "--as", WHO)
    _run(begun, capsys, "--no-rule", "graphical_abstract.max_labels", "--as", WHO)
    said = _confirm(begun, capsys, "graphical_abstract.required",
                    "The graphical abstract must be sent", "yes")  # fmt: skip
    states = {key: _rule(said, key)["state"] for key in journal_blocks.KEYS["graphical_abstract"]}
    assert states.pop("graphical_abstract.required") == "confirmed"
    assert states.pop("graphical_abstract.max_labels") == "none", "said of that rule alone"
    assert set(states.values()) == {"open"}


def test_none_of_a_block_is_refused_where_the_profile_states_a_rule_of_it(begun, capsys) -> None:
    _confirm(begun, capsys, "boxes.highlights", HIGHLIGHTS, "items_max=5")
    before = _text(begun)
    for act in (("--no-rule", "boxes", "--as", WHO), ("--take-out", "boxes")):
        said = _run(begun, capsys, *act, ends=2)
        assert said["error"]["code"] == "rule" and "boxes.highlights" in said["error"]["says"]
    assert _text(begun) == before


def test_one_rule_of_a_block_said_to_have_none_is_not_opened_alone(begun, capsys) -> None:
    _run(begun, capsys, "--no-rule", "figures", "--as", WHO)
    said = _run(begun, capsys, "--take-out", "figures.print", ends=2)
    assert said["error"]["code"] == "refused" and "--take-out figures" in said["error"]["says"]


@pytest.mark.parametrize("act", [("--take-out",), ("--no-rule",)])
def test_a_rule_written_by_hand_under_a_block_s_word_is_left_open(begun, capsys, act) -> None:
    """Nobody can say both that the pages have no rule of the figures' files and what one is: once
    that rule is taken out, the word on the whole is not what comes back."""
    _run(begun, capsys, "--no-rule", "graphical_abstract", "--as", WHO)
    with (begun / PROFILE).open("ab") as out:
        out.write(b"graphical_abstract:\n  required: true\n")
    said = _run(begun, capsys, *act, "graphical_abstract.required",
                *(("--as", WHO) if act == ("--no-rule",) else ()))  # fmt: skip
    states = {key: _rule(said, key)["state"] for key in journal_blocks.KEYS["graphical_abstract"]}
    assert states.pop("graphical_abstract.required") == ("none" if "--no-rule" in act else "open")
    assert set(states.values()) == {"open"}


def test_a_block_s_word_no_longer_stands_once_the_pages_changed(begun, capsys) -> None:
    _run(begun, capsys, "--no-rule", "figures", "--as", WHO)
    page = begun / PAGE
    page.write_text(page.read_text(encoding="utf-8") + "\nSend an EPS file.\n", encoding="utf-8")
    held = _rule(_run(begun, capsys), "figures.formats")
    assert (held["state"], held["person"]["stands"]) == ("open", False)


# -------------------------------------------------------------------- as it is listed


def test_the_list_counts_what_is_open_by_block(begun, capsys) -> None:
    _run(begun, capsys, "--no-rule", "figures", "--as", WHO)
    _confirm(begun, capsys, "boxes.highlights", HIGHLIGHTS, "items_min=3", "items_max=5",
             "item_max_chars=85", "required=yes")  # fmt: skip
    capsys.readouterr()
    assert main(["journal", str(begun)]) == 0
    lines = capsys.readouterr().out.splitlines()
    (box,) = [line for line in lines if " boxes.highlights " in line]
    assert "required, 3 to 5 items, an item of at most 85 characters" in box
    assert [line for line in lines if "figures" in line and "none" in line] == [
        f"  none         figures, the figures' files  ({WHO}, {TODAY})"]  # fmt: skip
    still = [line.split(":")[0] for line in lines if "nobody has" in line or "  nor of" in line]
    assert still == ["  nobody has said anything of",
                     "  nor of the boxes beside the abstract, boxes",
                     "  nor of the graphical abstract, graphical_abstract"]  # fmt: skip


@pytest.mark.parametrize(
    ("value", "said"),
    [
        ({"id": "a", "heading": "^a$"}, ""),
        ({"id": "a", "heading": "^a$", "items_min": 3, "items_max": 3}, "3 item(s)"),
        ({"id": "a", "heading": "^a$", "items_min": 3}, "at least 3 item(s)"),
        ({"id": "a", "heading": "^a$", "items_max": 1, "required": False},
         "asked for, at most 1 item(s)"),
        ({"id": "a", "heading": "^a$", "item_max_words": 20, "item_max_chars": 85, "max_words": 100,
          "headings": ["B", "C"], "file": "separate"},
         "an item of at most 85 characters and 20 words, at most 100 words in all, with B, C, as a "
         "file of its own"),
        ({"halftone": 300, "line_art": 1000}, "halftone 300, line art 1000"),
        ({"style_name": "Harvard"}, None),
        ({}, None),
    ],
)  # fmt: skip
def test_a_box_and_a_resolution_are_said_in_words(value: dict[str, Any], said: str | None) -> None:
    assert journal_blocks.said(value) == said
