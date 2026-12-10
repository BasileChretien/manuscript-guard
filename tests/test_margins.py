"""A table's totals held to their counts, and a count held back that a total gives away.

`stats/margins.py` reads a table as lines, each a total and the counts it totals: `audit`
says a total its counts do not add up to and categories over their column's n, and G2 says
a count held back ("<5") that what the manuscript prints gives away by subtraction
(`count-recoverable`), as `deposit` does of the tables it carries.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.digests import write_digest
from manuscript_guard.findings import FAIL, WARN
from manuscript_guard.gates.custodian import check_recoverable, recoverable
from manuscript_guard.stats.margins import count_in, is_total, over_n, said, sums_off
from manuscript_guard.text.tables import markdown_tables


def table(text: str):
    [found] = markdown_tables(text.strip("\n"))
    return found


def off(text: str) -> list[str]:
    return [wrong for _line, wrong in sums_off(table(text))]


def given_away(text: str, minimum: int | None = 5) -> list[tuple[int, int, bool]]:
    return [(found.member.count.line, found.value, found.line.explicit)
            for found in recoverable(table(text), minimum)]  # fmt: skip


# ---------------------------------------------------------------------------- the reading


@pytest.mark.parametrize("label", ["Total", "TOTAL", "Overall", "All", "**Total**",
                                   "Total (n = 1,200)", "Total, n (%)", "Total^a^", "total:"])
def test_a_total_is_its_word_with_nothing_but_an_n_after_it(label: str) -> None:
    assert is_total(label)


@pytest.mark.parametrize("label", ["Total cholesterol, mmol/L", "Overall survival",
                                   "All-cause death", "All other drugs",
                                   "Subtotal", "All patients"])
def test_a_label_that_starts_as_a_total_does_is_none(label: str) -> None:
    assert not is_total(label)


@pytest.mark.parametrize(("label", "read"), [("Total", True), ("Totals", True), ("All", True),
                                             ("Overall", True), ("Gesamt", False),
                                             ("Totale", False), ("All patients", False),
                                             ("Subtotal", False)])  # fmt: skip
def test_only_four_english_words_make_a_total_and_the_line_of_another_is_not_read(
    label: str, read: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A table's totals are read in English, as
    partitions, a line at a time", its point on the words that make a total): Total, Totals,
    All and Overall alone in their cell total the rows above them, and a wrong one is said;
    "Gesamt", "Totale", "All patients" and "Subtotal" total nothing, and their line is not
    read."""
    text = ("\n| | Cases | Controls |\n|---|---|---|\n| Sex | | |\n| Men | 60 | 50 |\n"
            f"| Women | 40 | 47 |\n| {label} | 99 | 97 |\n")  # fmt: skip
    assert is_total(label) is read
    said = [f"the '{label}' row, column 'Cases', prints 99, and the 2 rows above it add up to 100"]
    assert off(text) == (said if read else [])


@pytest.mark.parametrize(("text", "low", "high", "held"), [
    ("1,200", 1200, 1200, False), ("<5", 0, 4, True), ("\N{LESS-THAN OR EQUAL TO}4", 0, 4, True),
    ("< 5 (<1.2)", 0, 4, True), ("<10", 0, 9, True), ("12 (30.0%)", 12, 12, False),
])  # fmt: skip
def test_a_count_is_a_whole_number_an_n_or_a_count_held_back(text, low, high, held) -> None:
    found = count_in(text)
    assert (found.low, found.high, found.held) == (low, high, held)


@pytest.mark.parametrize("text", ["<0.001", "12.5", "-", "\N{EM DASH}", "", "NA", "54 (12)"])
def test_a_p_a_decimal_a_dash_and_a_mean_are_no_count(text: str) -> None:
    # "54 (12)" is shaped like an n (%): read with `share=False`, as a display is, it is no
    # count; in a table it is one only where its share is its n over its column's n.
    assert count_in(text, share=False) is None


# ------------------------------------------------------------------------------ sum-off


ROWS = """
| Characteristic | Cases | Controls |
|---|---|---|
| All reports | 4,000 | 3,000 |
| Sex | | |
| Men | 60 | 50 |
| Women | 40 | 47 |
| Total | 100 | 100 |
"""


def test_a_total_row_totals_its_run_and_a_column_off_is_said() -> None:
    """The row of all reports is above the characteristic's label, and no part of its
    total; the column of controls adds up to 97, and its total prints 100."""
    assert off(ROWS) == ["the 'Total' row, column 'Controls', prints 100, and the 2 rows "
                         "above it add up to 97"]  # fmt: skip


def test_a_total_column_totals_the_columns_since_the_labels() -> None:
    text = """
| | Cases | Controls | Total | P |
|---|---|---|---|---|
| Men | 60 | 50 | 110 | 0.04 |
| Women | 40 | 47 | 88 | 1 |
"""
    assert off(text) == ["the 'Total' column, row 'Women', prints 88, and the 2 cells before "
                         "it add up to 87"]  # fmt: skip


def test_a_line_with_a_dash_an_empty_cell_or_a_mean_in_it_is_not_read() -> None:
    text = """
| | Cases | Controls | Total |
|---|---|---|---|
| Men | \N{EM DASH} | 50 | 99 |
| Women | 40 | | 99 |
| Age, mean (SD) | 54 (12) | 55 (11) | 54 (12) |
| Total | 99 | 99 | 198 |
"""
    assert off(text) == []


def test_a_count_held_back_is_every_count_its_bound_allows() -> None:
    text = """
| | Cases | Controls |
|---|---|---|
| Sex | | |
| Men | <5 | 50 |
| Women | <5 | 47 |
| Total | 9 | 97 |
"""
    # Two held back are 8 at the most.
    assert off(text) == ["the 'Total' row, column 'Cases', prints 9, and the 2 rows above it "
                         "add up to 0 to 8"]  # fmt: skip


# --------------------------------------------------------------------------- the header n


def test_categories_over_their_columns_n_are_said_and_fewer_are_not() -> None:
    text = """
| | Cases (n = 120) | Controls (n = 100) |
|---|---|---|
| Region | | |
| North | 70 (50.0) | 40 (50.0) |
| South | 70 (50.0) | 40 (50.0) |
"""
    found = over_n(table(text))
    assert [(one.line, one.message) for one in found] == [
        (4, "the categories of 'Region' in column 'Cases (n = 120)' add up to 140, more than "
            "its n = 120, and their shares to 100")]  # fmt: skip
    assert [one.rounding for one in found] == [False]


def test_categories_over_their_n_by_no_more_than_rounding_are_said_as_rounding() -> None:
    """Basile, 2026-11-11, after the corpus of 52 real preprints (slug psych): a survey of 22
    countries prints weighted counts, each rounded, under "N = 12,765^1^", and the age groups
    add up to 12,766. Over by no more than half a count for each category and half for the
    n, rounded down, is what rounding can make; one more than that is a contradiction
    still."""
    text = """
| Characteristic | N = 12,765^1^ | Panel (n = 120) | Pooled (n = 300) |
|---|---|---|---|
| Age group | | | |
| 18-29 | 2,553 (20.0) | 30 (25.0) | 76 (25.0) |
| 30-44 | 3,830 (30.0) | 30 (25.0) | 75 (25.0) |
| 45-59 | 3,829 (30.0) | 30 (25.0) | 75 (25.0) |
| 60 or over | 2,554 (20.0) | 32 (25.0) | 77 (25.0) |
"""
    found = over_n(table(text))
    # 4 categories: 12,766 and 122 are within 2 of their n, 303 is not.
    assert [(one.line, one.rounding) for one in found] == [(4, True), (4, True), (4, False)]
    assert found[0].message == (
        "the categories of 'Age group' in column 'N = 12,765^1^' add up to 12766, 1 more than "
        "its n = 12765, and their shares to 100: the gap may be rounding of weighted counts, "
        "as 4 counts and the n, each rounded to a whole number, can differ by up "
        "to 2")  # fmt: skip
    assert found[2].message.endswith("add up to 303, more than its n = 300, and their shares "
                                     "to 100")  # fmt: skip


@pytest.mark.parametrize(("categories", "allowed"),
                         [(1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3), (20, 10)])
def test_rounding_allows_half_a_count_a_category_and_half_for_the_n(
    categories: int, allowed: int
) -> None:
    from manuscript_guard.stats.margins import rounding_allowance, within_rounding

    assert rounding_allowance(categories) == allowed
    assert within_rounding(100 + allowed, 100, categories)
    assert not within_rounding(100 + allowed + 1, 100, categories)
    # Fewer is missing data, said nowhere; equal is no gap.
    assert not within_rounding(99, 100, categories)
    assert not within_rounding(100, 100, categories)


# ---------------------------------------------------------------------- given away


def test_a_count_held_back_beside_its_total_is_given_away() -> None:
    text = ROWS.replace("| 40 | 47 |", "| <5 | 47 |").replace("| 100 | 100 |", "| 63 | 97 |")
    assert given_away(text) == [(6, 3, True)]
    [found] = recoverable(table(text), 5)
    assert said(found) == ("<5 in row 'Women', column 'Cases' can only be 3: the 'Total' row, "
                           "column 'Cases', prints 63, and the other row above it leaves 3 "
                           "of it")  # fmt: skip


def test_a_total_that_is_no_sum_is_said_to_be_off_and_gives_a_count_away_it_does_not() -> None:
    """A known gap (DESIGN.md, Known gaps, "A table's totals are read in English, as
    partitions, a line at a time", its point on a total taken for a sum): a "Total" of
    patients with any of several events that overlap is said to be off when it is right, and
    a count held back beside it is said to be the value the sum would leave."""
    overlapping = """
| | Cases | Controls |
|---|---|---|
| Events | | |
| Bleeding | 30 | 20 |
| Stroke | 25 | 15 |
| Total | 40 | 30 |
"""
    assert off(overlapping) == [
        "the 'Total' row, column 'Cases', prints 40, and the 2 rows above it add up to 55",
        "the 'Total' row, column 'Controls', prints 30, and the 2 rows above it add up to 35"]
    held = overlapping.replace("| 30 | 20 |", "| 38 | 20 |").replace("| 25 | 15 |", "| <5 | 15 |")
    assert given_away(held) == [(5, 2, True)]
    # Rows that are subtypes of the row above them: breast cancers among any cancer.
    subtypes = """
| | Cases | Controls |
|---|---|---|
| Any cancer | 40 | 30 |
| Breast | 25 | 20 |
| Total | 40 | 30 |
"""
    assert off(subtypes) == [
        "the 'Total' row, column 'Cases', prints 40, and the 2 rows above it add up to 65",
        "the 'Total' row, column 'Controls', prints 30, and the 2 rows above it add up to 50"]


def test_two_held_back_in_a_line_with_room_between_them_are_not_given_away() -> None:
    text = ROWS.replace("| 60 | 50 |", "| <5 | 50 |").replace("| 40 | 47 |", "| <5 | 47 |")
    assert given_away(text.replace("| 100 | 100 |", "| 5 | 97 |")) == []
    # Unless the total leaves them one count each: 8 is 4 and 4.
    assert given_away(text.replace("| 100 | 100 |", "| 8 | 97 |")) == [(5, 4, True),
                                                                       (6, 4, True)]


def test_a_minimum_says_which_counts_given_away_are_forbidden() -> None:
    text = ROWS.replace("| 40 | 47 |", "| <10 | 47 |").replace("| 100 | 100 |", "| 67 | 97 |")
    assert given_away(text, 5) == []
    assert given_away(text, 10) == given_away(text, None) == [(6, 7, True)]
    # Nought is no small cell.
    assert given_away(text.replace("| 67 |", "| 60 |"), None) == []


def test_only_the_header_n_giving_it_away_is_not_explicit() -> None:
    text = """
| | Cases (n = 120) | Controls |
|---|---|---|
| Region | | |
| North | 60 | 40 |
| South | <5 | 40 |
| East | 57 | 40 |
"""
    assert given_away(text) == [(5, 3, False)]
    # A total row beside it is printed, and says it first.
    printed = text + "| Total | 120 | 120 |\n"
    assert given_away(printed) == [(5, 3, True)]


def test_categories_with_no_label_of_their_own_make_no_line_under_the_header_n() -> None:
    """A known gap (DESIGN.md, Known gaps, "A table's totals are read in English, as
    partitions, a line at a time", its point on a characteristic with no label): under a
    label, the regions are a line under the header n, which gives the count held back away;
    a table that is the one characteristic, with no such label, has no header line."""
    labelled = """
| | Cases (n = 100) | Controls (n = 100) |
|---|---|---|
| Region | | |
| North | 97 | 40 |
| South | <5 | 60 |
"""
    assert given_away(labelled) == [(5, 3, False)]
    assert given_away(labelled.replace("| Region | | |\n", "")) == []


# ------------------------------------------------------------------ round 1 of #469


def test_a_second_header_row_of_years_is_no_row_of_counts() -> None:
    """A Word table with a two-row header: "Year" spans three columns, and the years are
    under it in a row with no label. They are the header's, and no part of the total's."""
    from manuscript_guard.text.tables import TableCell

    def row(at: int, *cells: str | tuple[str, int]) -> tuple:
        return tuple(TableCell(c, at) if isinstance(c, str) else TableCell(c[0], at, c[1])
                     for c in cells)  # fmt: skip

    drawn = (row(1, "Drug", ("Year", 3), "Total"), row(2, "", "2019", "2020", "2021", ""),
             row(3, "A", "4", "5", "6", "15"), row(4, "B", "5", "6", "7", "18"),
             row(5, "Total", "9", "11", "13", "33"))  # fmt: skip
    assert sums_off(drawn) == []


def test_a_total_header_spanning_several_columns_totals_none_of_them() -> None:
    """A known gap (DESIGN.md, Known gaps, "A table's totals are read in English, as
    partitions, a line at a time", its point on a spanning total header): "Total" over an
    "n | %" pair totals neither, so a wrong total under it is not said, where a "Total" over
    one column is."""
    from manuscript_guard.text.tables import TableCell

    def row(at: int, *cells: str | tuple[str, int]) -> tuple:
        return tuple(TableCell(c, at) if isinstance(c, str) else TableCell(c[0], at, c[1])
                     for c in cells)  # fmt: skip

    spanned = (row(1, "", ("Cases", 2), ("Controls", 2), ("Total", 2)),
               row(2, "", "n", "%", "n", "%", "n", "%"),
               row(3, "Men", "60", "50.0", "50", "50.0", "111", "50.0"))  # fmt: skip
    assert sums_off(spanned) == []
    single = (row(1, "", "Cases", "Controls", "Total"), row(2, "Men", "60", "50", "111"))
    assert [wrong for _line, wrong in sums_off(single)] == [
        "the 'Total' column, row 'Men', prints 111, and the 2 cells before it add up to 110"]


def test_a_header_row_repeated_down_the_table_heads_a_panel_of_its_own() -> None:
    """A header repeated further down was not read, so a second panel's categories were held
    to the first panel's n (F10 of the 2026-11-09 triage). A row that gives the first
    header's column names, under its label or none, opens a panel: its n is the one it
    prints, and where it prints none the panel has none (Basile, 2026-12-09)."""
    first = """
| | Cases (n = 100) | Controls (n = 100) |
|---|---|---|
| Sex | | |
| Men | 60 (60.0) | 50 (50.0) |
| Women | 40 (40.0) | 50 (50.0) |
"""
    second = ("| Region | | |\n| North | 180 (60.0) | 150 (50.0) |\n"
              "| South | 120 (40.0) | 150 (50.0) |\n")  # fmt: skip
    held = second.replace("| 180 (60.0) |", "| 297 |").replace("| 120 (40.0) |", "| <5 |")
    # No n printed: the panel is held to none, and no count is worked out from one.
    assert over_n(table(first + "| | Cases | Controls |\n" + second)) == []
    assert given_away(first + "| | Cases | Controls |\n" + held) == []
    # Its own n: the categories add up to it, and a count held back is worked out from it.
    own = "| | Cases (n = 300) | Controls (n = 300) |\n"
    assert over_n(table(first + own + second)) == []
    assert given_away(first + own + held) == [(9, 3, False)]
    # An n the categories exceed: said of the panel's own column.
    found = over_n(table(first + "| | Cases (n = 200) | Controls (n = 200) |\n" + second))
    assert [(one.line, one.message) for one in found] == [
        (8, f"the categories of 'Region' in column '{column} (n = 200)' add up to 300, more "
            "than its n = 200, and their shares to 100") for column in ("Cases", "Controls")]
    # Under the first header's own label too.
    labelled = first.replace("| | Cases (n = 100)", "| Characteristic | Cases (n = 100)")
    assert over_n(table(labelled + "| Characteristic | Cases | Controls |\n" + second)) == []


def test_a_header_repeated_under_other_names_is_not_read() -> None:
    """A known gap (Known gaps, "A table's totals are read in English, as partitions, a line
    at a time", its point on a repeated header): only the first header's own column names
    open a panel, so a second panel headed by other names, or by the same in another order,
    keeps the first header's n. A first row of counts with no label is the header, and its
    counts are in no line."""
    first = """
| | Cases (n = 100) | Controls (n = 100) |
|---|---|---|
| Sex | | |
| Men | 60 (60.0) | 50 (50.0) |
| Women | 40 (40.0) | 50 (50.0) |
"""
    second = ("| Region | | |\n| North | 180 (60.0) | 150 (50.0) |\n"
              "| South | 120 (40.0) | 150 (50.0) |\n")  # fmt: skip
    for other in ("| | Patients | Referents |\n", "| | Controls | Cases |\n"):
        assert [one.line for one in over_n(table(first + other + second))] == [8, 8]
    counted = ("\n| | 40 | 60 |\n|---|---|---|\n| Men | 30 | 50 |\n| Women | 10 | 9 |\n"
               "| Total | 40 | 60 |\n")  # fmt: skip
    assert off(counted) == ["the 'Total' row, column '60', prints 60, and the 2 rows above it "
                            "add up to 59"]  # fmt: skip


def test_an_n_percent_is_a_count_though_its_shares_fall_short_of_100() -> None:
    text = """
| Characteristic | Cases (n = 120) | Controls (n = 200) |
|---|---|---|
| Sex | | |
| Men | 60 (50.0) | 100 (50.0) |
| Women | 57 (47.5) | 97 (48.5) |
| Other | <5 | <5 |
| Total | 120 | 200 |
"""
    assert given_away(text) == [(6, 3, True), (6, 3, True)]


def test_totals_a_bounded_share_a_row_of_words_and_a_subgroup_are_read() -> None:
    """"Totals" is a total; "12 (<0.1)" is the count 12; "NR | NR" changes no column; and a
    column headed "HR+" is a subgroup, where "HR" alone is a ratio."""
    assert is_total("Totals")
    assert count_in("12 (<0.1)").low == 12 and count_in("12 (<1%)").high == 12
    text = """
| | HR+ (n = 30,000) | HR- (n = 40) | Total |
|---|---|---|---|
| Men | 12 (<0.1) | 20 | 33 |
| Not recorded | NR | NR | NR |
| Women | <5 | 17 | 20 |
"""
    assert off(text) == ["the 'Total' column, row 'Men', prints 33, and the 2 cells before "
                         "it add up to 32"]  # fmt: skip
    assert given_away(text) == [(5, 3, True)]
    assert off(text.replace("HR+ (n = 30,000)", "HR (95% CI)")) == []


# ------------------------------------------------------------------ round 2 of #469


def test_a_mean_and_its_sd_beside_a_total_column_is_no_count() -> None:
    text = """
| Characteristic | Cases | Controls | Total |
|---|---|---|---|
| Age, years | 54 (12) | 56 (11) | 55 (12) |
| Men | 60 | 50 | 110 |
"""
    assert off(text) == []


def test_a_bare_measure_under_a_total_column_is_read_as_counts_unless_named() -> None:
    """A known gap (DESIGN.md, Known gaps, "A table's totals are read in English, as
    partitions, a line at a time", its point on whole-number measures): a median of 24
    months printed bare under a Total column is read as counts, and said to be off; with
    the statistic in its label, it is not read."""
    text = """
| | Cases | Controls | Total |
|---|---|---|---|
| Follow-up, months | 24 | 30 | 26 |
"""
    assert off(text) == ["the 'Total' column, row 'Follow-up, months', prints 26, and the 2 "
                         "cells before it add up to 54"]  # fmt: skip
    assert off(text.replace("Follow-up, months", "Follow-up, median months")) == []


@pytest.mark.parametrize("marker", ["n (%)", "N = 120 | N = 200 | N = 320",
                                    "n = 120 (%) | n = 200 (%) | N = 320 (%)"])
def test_a_header_row_of_n_markers_leaves_the_total_column(marker: str) -> None:
    cells = marker if "|" in marker else " | ".join([marker] * 3)
    text = f"""
| | Cases | Controls | Total |
|---|---|---|---|
| | {cells} |
| Men | 60 | 100 | 160 |
| Women | 55 | 97 | 152 |
| Other | <5 | 4 | 7 |
"""
    assert given_away(text) == [(6, 3, True)]


def test_a_ratio_in_brackets_inside_a_longer_label_bars_nothing() -> None:
    text = """
| | Hormone receptor (HR) positive | Negative | Total |
|---|---|---|---|
| Men | 60 | 50 | 111 |
"""
    assert off(text) == ["the 'Total' column, row 'Men', prints 111, and the 2 cells before "
                         "it add up to 110"]  # fmt: skip


# ------------------------------------------------------------ the fix-only round of #469


def test_a_percent_column_is_no_column_of_counts() -> None:
    text = """
| Characteristic | n | % |
|---|---|---|
| North | 40 | 33 |
| South | 40 | 33 |
| East | 40 | 33 |
| Total | 120 | 100 |
"""
    assert off(text) == []
    # The arms' names over a second header row of n and %.
    split = ("| | Cases | | Controls | |\n|---|---|---|---|---|\n| | n | % | n | % |\n"
             "| North | 40 | 33 | 30 | 33 |\n| South | 40 | 33 | 30 | 33 |\n"
             "| East | 40 | 33 | 30 | 33 |\n| Total | 120 | 100 | 90 | 100 |\n")  # fmt: skip
    assert off(split) == []


def test_an_n_percent_with_no_known_n_is_no_count() -> None:
    text = """
| Characteristic | Cases | Controls | Total |
|---|---|---|---|
| | n (%) | n (%) | n (%) |
| Age, years | 54 (12) | 56 (11) | 55 (12) |
"""
    assert off(text) == []


def test_an_n_percent_with_no_n_printed_hides_what_a_total_would_give_away() -> None:
    """A known gap (DESIGN.md, Known gaps, "A table's totals are read in English, as
    partitions, a line at a time", its point on an n (%) with no known n): with no n in the
    header and no total row below, the n (%) cells are no counts, and the women held back
    are not worked out, where the header's n or a total row gives them away as 4."""
    text = """
| | Cases | Controls |
|---|---|---|
| Sex | | |
| Men | 60 (60.0) | 50 (50.0) |
| Women | <5 | 47 (47.0) |
| Other | 36 (36.0) | 3 (3.0) |
"""
    assert given_away(text) == []
    header = text.replace("| Cases | Controls |", "| Cases (n = 100) | Controls (n = 100) |")
    assert given_away(header) == [(5, 4, False)]
    assert given_away(text + "| Total | 100 | 100 |\n") == [(5, 4, True)]
    # Nor is a total they do not add up to said, until the header prints an n.
    totalled = """
| | Cases | Controls | Total |
|---|---|---|---|
| Men | 60 (60.0) | 50 (50.0) | 111 (55.5) |
"""
    assert off(totalled) == []
    printed = totalled.replace("| Cases | Controls | Total |",
                               "| Cases (n = 100) | Controls (n = 100) | Total (n = 200) |")
    assert off(printed) == ["the 'Total (n = 200)' column, row 'Men', prints 111 (55.5), and "
                            "the 2 cells before it add up to 110"]  # fmt: skip


def test_categories_whose_shares_add_up_to_100_are_shares_of_their_sum() -> None:
    text = """
| | Cases | Controls |
|---|---|---|
| Sex | | |
| Men | 60 (50.0) | 100 (50.0) |
| Women | 60 (50.0) | 100 (50.0) |
| Total | 121 | 200 |
"""
    assert off(text) == ["the 'Total' row, column 'Cases', prints 121, and the 2 rows above "
                         "it add up to 120"]  # fmt: skip


def test_a_total_rows_count_is_the_n_its_columns_shares_are_of() -> None:
    """With no n in the header, the total row's count is the n the shares are held to: the
    shares fall short of 100 where a category is held back, and are read all the same."""
    text = """
| Characteristic | Cases | Controls |
|---|---|---|
| Sex | | |
| Men | 60 (50.0) | 100 (50.0) |
| Women | 57 (47.5) | 97 (48.5) |
| Other | <5 | <5 |
| Total | 120 | 200 |
"""
    assert given_away(text) == [(6, 3, True), (6, 3, True)]
    # A share that is not its n over that count is no count, and the line is not read.
    assert given_away(text.replace("57 (47.5)", "57 (12.0)")) == [(6, 3, True)]


def test_a_header_marker_is_read_clean_and_a_ratio_by_its_name_bars_its_column() -> None:
    from manuscript_guard.stats import margins

    assert margins._marker("N = 120") and margins._marker("n (%)")
    assert not margins._marker("2019") and not margins._marker("%")
    text = """
| | Cases | Controls | Total |
|---|---|---|---|
| | N = 120^a^ | n (%)\N{DAGGER} | N = 320 |
| Men | 60 | 100 | 160 |
| Women | 55 | 97 | 152 |
| Other | <5 | 4 | 7 |
"""
    assert given_away(text) == [(6, 3, True)]
    for named in ("Odds ratio (OR)", "Hazard ratio (HR)"):
        ratio = f"""
| | Cases | {named} | Total |
|---|---|---|---|
| Men | 60 | 2 | 60 |
"""
        assert off(ratio) == []


# --------------------------------------------------------------------------- G2 in check


def _custodian(root: Path, minimum: int) -> None:
    paper = root / "paper.yaml"
    document = yaml.safe_load(paper.read_text(encoding="utf-8"))
    document["custodian"] = {"minimum_cell_count": minimum}
    paper.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def _edit(root: Path, change) -> None:
    fragment = root / "results" / "01_disproportionality.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    change(document)
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)


def _given_away(root: Path) -> list[tuple[str, str, str]]:
    project, _ = load_project(root)
    _, results, _, _ = load_namespace(project)
    return [(f.code, f.severity, f.message) for f in check_recoverable(project, results).findings]


def _total_row(document: dict) -> None:
    document["tables"]["two_by_two"]["rows"] = [
        ["example-drug", "<5", "349"], ["All other drugs", "194", "3380"],
        ["Total", "197", "3729"]]  # fmt: skip


def test_g2_warns_of_a_count_a_bound_tables_total_gives_away(project: Path) -> None:
    """A total read from a table's label alone may be no sum, the patients with any of
    several events: a warning (Basile, 2026-10-29)."""
    _edit(project, _total_row)
    assert _given_away(project) == []  # no minimum declared
    _custodian(project, 5)
    assert _given_away(project) == [(
        "count-recoverable", WARN, "table.two_by_two: <5 in row 'example-drug', column "
        "'Hepatic injury' can only be 3: the 'Total' row, column 'Hepatic injury', prints "
        "197, and the other row above it leaves 3 of it, if the total is the sum of the "
        "counts beside it, which nothing declares")]  # fmt: skip
    # A table the manuscript does not bind prints nothing.
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    (project / "manuscript" / "main.md").write_text(text.replace("{{table.two_by_two}}", ""),
                                                    encoding="utf-8")  # fmt: skip
    assert _given_away(project) == []


def test_g2_only_warns_where_the_header_n_alone_gives_it_away(project: Path) -> None:
    def by_n(document: dict) -> None:
        document["tables"]["two_by_two"]["columns"] = ["", "Cases (n = 197)", "Controls"]
        document["tables"]["two_by_two"]["rows"] = [
            ["Sex", "", ""], ["Men", "<5", "349"], ["Women", "194", "3380"]]  # fmt: skip

    _custodian(project, 5)
    _edit(project, by_n)
    [(code, severity, message)] = _given_away(project)
    assert (code, severity) == ("count-recoverable", WARN)
    assert message.endswith("if every one of the column has one of the categories")


def _bind(root: Path, sentence: str) -> None:
    main = root / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8") + f"\n{sentence}\n", encoding="utf-8")


def test_g2_says_a_count_a_declared_sum_gives_away(project: Path) -> None:
    def summed(document: dict) -> None:
        document["values"]["cohort.n_men"] = {"value": 3, "display": "<5"}
        document["values"]["cohort.n_women"] = {"value": 423, "display": "423"}
        document["relations"].append({"kind": "sum", "key": "cohort.n_drug_reports",
                                      "of": ["cohort.n_men", "cohort.n_women"]})

    _custodian(project, 5)
    _edit(project, summed)
    assert _given_away(project) == []  # the men are bound nowhere
    _bind(project, "Men {{results.cohort.n_men}}, women {{results.cohort.n_women}}.")
    assert [(c, s) for c, s, _m in _given_away(project)] == [("count-recoverable", FAIL)]
    assert "<5 in results.cohort.n_men can only be 3" in _given_away(project)[0][2]
    # A value that is not whole is no count, whatever its display rounds it to.
    _edit(project, lambda document: document["values"]["cohort.n_women"].update(value=423.4))
    assert _given_away(project) == []


def test_g2_says_a_count_a_flows_step_gives_away_unless_its_reasons_overlap(
    project: Path,
) -> None:
    def flowed(overlapping: bool):
        def change(document: dict) -> None:
            for key, value, display in (("flow.f.stage.1", 50, "50"),
                                        ("flow.f.stage.2", 46, "46"),
                                        ("flow.f.excluded.1.1", 3, "<5"),
                                        ("flow.f.excluded.1.2", 1, "<5")):  # fmt: skip
                document["values"][key] = {"value": value, "display": display}
            document["flows"]["f"] = {
                "stages": [{"label": "Assessed", "key": "flow.f.stage.1"},
                           {"label": "Included", "key": "flow.f.stage.2"}],
                "exclusions": [[{"reason": "Declined", "key": "flow.f.excluded.1.1"},
                                {"reason": "Moved", "key": "flow.f.excluded.1.2"}]],
                "overlapping": overlapping}  # fmt: skip
        return change

    _custodian(project, 5)
    _bind(project, "Of {{results.flow.f.stage.1}}, {{results.flow.f.excluded.1.1}} declined "
          "and {{results.flow.f.excluded.1.2}} moved; {{results.flow.f.stage.2}} took part.")
    _edit(project, flowed(False))
    # Two held back, which 4 leaves as 3 and 1, or 2 and 2, or 1 and 3, or 4 and 0.
    assert _given_away(project) == []
    _edit(project, lambda document: document["values"]["flow.f.excluded.1.2"].update(
        display="1"))  # fmt: skip
    assert [(c, s) for c, s, _m in _given_away(project)] == [("count-recoverable", FAIL)]
    _edit(project, flowed(True))
    _edit(project, lambda document: document["values"]["flow.f.excluded.1.2"].update(
        display="1"))  # fmt: skip
    assert _given_away(project) == []


def test_three_counts_rounded_up_against_an_n_rounded_down_are_rounding() -> None:
    """Round 1 of #625: three categories weighted 11.5 each print 12, 12 and 12, 36 in all,
    and their weighted total of 34.5 prints 34: two over, from three counts, which half a
    count a category alone (one) did not allow."""
    from manuscript_guard.stats.margins import within_rounding

    assert within_rounding(36, 34, 3)
    assert not within_rounding(37, 34, 3)


def test_twenty_categories_over_their_n_by_ten_are_rounding() -> None:
    """Round 1 of #625: the allowance grows with the categories, so twenty countries over
    their n by ten are a note, and by eleven a contradiction (DESIGN.md, Known gaps)."""
    names = [f"Country {i}" for i in range(1, 21)]

    def text(gap: int) -> str:
        counts = [50] * 19 + [50 + gap]
        rows = "".join(f"| {name} | {c} (5.0) |\n" for name, c in zip(names, counts, strict=True))
        return "| | All (n = 1000) |\n|---|---|\n| Country | |\n" + rows

    [noted] = over_n(table(text(10)))
    assert noted.rounding and "add up to 1010, 10 more than its n = 1000" in noted.message
    [failed] = over_n(table(text(11)))
    assert not failed.rounding and "add up to 1011, more than its n = 1000" in failed.message
