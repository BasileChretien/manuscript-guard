"""What the audit and its companion commands say keeps its pattern and its values (`said`), as a
finding of `check` does: each sentence here is held to the English it was, and to what it is made
of. `tests/test_said.py` holds the rest of the package."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from manuscript_guard import audit
from manuscript_guard.auditing import (
    adjusted as asked,
)
from manuscript_guard.auditing import (
    baseline,
    displays,
    registration,
    spreads,
    statements,
)
from manuscript_guard.auditing import skew as audited_skew
from manuscript_guard.cli import main
from manuscript_guard.emit import flow_problem
from manuscript_guard.registrations import CLINICALTRIALS, ISRCTN
from manuscript_guard.said import Said, made_of
from manuscript_guard.stats import (
    flows,
    granularity,
    interval_words,
    intervals,
    margins,
    one_sided,
    reported,
    shares,
)
from manuscript_guard.text.tables import markdown_tables

HERE = Path("paper.md")


def _says(said: str, text: str, pattern: str, /, **values: object) -> None:
    """`said` is `text` in English, made of `pattern` and `values`; a value given as a text is
    held to the text it is shown as, whether it is a sentence of its own or not."""
    assert said == text
    assert isinstance(said, Said) and said.pattern == pattern
    assert dict(said.values) == values


def _test(kind: str = "t", statistic: str = "2.1", sign: str = "=", p: str = "0.03"):
    return reported.Reported(kind, statistic, ("20",) if kind != "z" else (), sign, p, 0, 5, None)


def _verdict(low: float, high: float, decision: bool = False, p: float = 0.03) -> reported.Verdict:
    return reported.Verdict(low, high, p, p, True, decision)


# --- the arithmetic of the text


def test_a_test_whose_p_does_not_follow_has_a_pattern_for_each_way_of_saying_it() -> None:
    _says(reported.described(_test(), _verdict(0.048, 0.049)),
          "t(20) = 2.1 gives a two-sided P between 0.048 and 0.049, and the text says P = 0.03",
          "{gives}, and the text says P {sign} {p}",
          gives="t(20) = 2.1 gives a two-sided P between 0.048 and 0.049", sign="=",
          p="0.03")  # fmt: skip
    said = reported.described(_test("F"), _verdict(0.2, 0.2, decision=True), 0.05)
    assert said.pattern == ("{gives}, and the text says P {sign} {p}, on the other side of "
                            "{alpha}")  # fmt: skip
    assert said.values["alpha"] == "0.05"
    assert said.values["gives"].pattern == "{statistic} gives a P of {low}"


def test_a_question_on_an_adjusted_p_says_what_it_quotes_and_where_apart() -> None:
    placer = SimpleNamespace(said=lambda line: f"Methods, paragraph {line}")
    test, verdict = _test(), _verdict(0.048, 0.048)
    described = reported.described(test, verdict)
    other = asked.Statement(Path("b/methods.md"), 12, "adjusted by Holm's method")
    one = asked.asked_p(test, verdict, other, HERE, {}, described, "ctx", 3)
    assert one.message.startswith(
        'The paper says its P values are adjusted ("adjusted by Holm\'s method", methods.md, '
        "line 12). P = 0.03 is larger than the 0.048 that t(20) = 2.1 gives on its own.")
    assert one.message.values["said"].pattern == '("{quote}", {file}, {place})'
    assert made_of(one.message.values["said"])["values"]["place"] == {
        "pattern": "line {line}", "values": {"line": 12}}  # fmt: skip
    assert one.refereed.pattern.startswith("{described}; the paper says its P values are adjusted")
    assert one.refereed.values["described"] is described
    placed = asked.asked_p(test, verdict, asked.Statement(HERE, 12, "Holm"), HERE,
                           {HERE: placer}, described, "ctx", 3)  # fmt: skip
    assert placed.message.values["said"] == '("Holm", Methods, paragraph 12)'
    assert placed.message.values["said"].pattern == '("{quote}", {place})'


@pytest.mark.parametrize(("p", "of"), [("0.024", "is half the {gives}"),
                                       ("0.976", "is 1 less half the {gives}")])  # fmt: skip
def test_a_question_on_a_one_sided_p_is_a_pattern_for_each_direction(p: str, of: str) -> None:
    test = _test(p=p)
    verdict = _verdict(0.048, 0.048, p=float(p))
    said = one_sided.asked_one_sided(test, verdict, '("one-sided", line 2)')
    assert of in said.pattern and said.values["gives"] == "0.0480"
    assert ("the effect going the other way" in said.pattern) is (p == "0.976")
    assert one_sided.referee_one_sided("X", "(here)").values == {"described": "X", "said": "(here)"}


def test_an_interval_s_own_findings_give_the_interval_and_the_numbers_apart() -> None:
    one = intervals.ReportedInterval("ratio", "OR", "1.5", "0.4", "2.2", "95", ("=", "0.03"), 0, 5,
                                     None)  # fmt: skip
    written = one.written
    _says(intervals.described_outside(one), f"{written}: the estimate is outside its own interval",
          "{interval}: the estimate is outside its own interval", interval=written)  # fmt: skip
    assert intervals.described_asymmetry(one, 0.153).values == {"interval": written, "share": "15%"}
    against = intervals.described_against(one, intervals.AgainstP(False, 0.05, 1))
    _says(against, f"{written} includes 1, and P = 0.03 is below 0.05",
          "{interval} includes {null}, and P {sign} {p} is below {alpha}", interval=written,
          null=1, sign="=", p="0.03", alpha="0.05")  # fmt: skip
    assert intervals.described_against(one, intervals.AgainstP(True, 0.05, 1)).pattern == (
        "{interval} excludes {null}, and P {sign} {p} is above {alpha}")
    worded = interval_words.Worded(interval_words.SIGNIFICANCE, (one, one), ("reduced",), ())
    said = interval_words.described(worded, 0.05)
    assert said.pattern == ("{included}, so none is significant at {alpha}, and the sentence "
                            "says {words}")  # fmt: skip
    assert made_of(said)["values"]["included"]["values"]["last"] == {
        "pattern": "{interval} includes {null}", "values": {"interval": written, "null": 1}}
    alone = interval_words.Worded(interval_words.SIGNIFICANCE, (one,), ("reduced",), ())
    assert "so it is not significant" in interval_words.described(alone, 0.05).pattern
    far = interval_words.Worded(interval_words.NO_EFFECT, (one,), ("no effect",),
                                (("low", "0.4"), ("high", "2.2")))  # fmt: skip
    reach = interval_words.described(far, 0.05).values["reach"]
    assert reach == "as low as 0.4 or as high as 2.2"
    assert reach.values["first"].pattern == "as low as {bound}"


def test_a_mean_of_whole_numbers_says_what_it_is_of_apart() -> None:
    said = granularity.described("3.47", 28, 1)
    assert said.startswith("3.47 cannot be the mean of 28 whole numbers: the totals either side, ")
    assert said.pattern == "{said}; it can be the mean of {of}"
    assert said.values["of"].pattern == "{n} whole numbers"
    assert said.values["said"].values["of"] == "28 whole numbers"
    items = granularity.described("3.47", 7, 2)
    assert items.values["said"].values["of"].pattern == "{n} people answering {items} items each"
    _says(granularity.sd_described("3.47", "1.2", 1),
          "an SD of 1.2 cannot go with a mean of 3.47 of 1 whole numbers: one number has no SD",
          "an SD of {sd} cannot go with a mean of {mean} of {of}: one number has no SD",
          sd="1.2", mean="3.47", of="1 whole numbers")  # fmt: skip
    _says(granularity.binary_described("0.50", "0.90", 4),
          "an SD of 0.90 cannot go with a mean of 0.50 of 4 numbers each 0 or 1: 2 ones of 4 give "
          "the mean, and an SD of 0.58",
          "an SD of {sd} cannot go with a mean of {mean} of {n} numbers each 0 or 1: {gives}",
          sd="0.90", mean="0.50", n=4,
          gives="2 ones of 4 give the mean, and an SD of 0.58")  # fmt: skip
    near = granularity.binary_described("0.40", "0.50", 4)
    assert near == "0.40 cannot be the mean of 4 numbers each 0 or 1: 1 ones give 0.25 and 2 ones "\
        "give 0.50"  # fmt: skip
    assert near.values["given"].values["first"].pattern == "{ones} ones give {mean}"


# --- the tables


def _grid(text: str):
    (grid,) = markdown_tables(text)
    return grid


NOTED = """| | Treated (n = 28), mean (SD) |
|---|---|
| Score^a^ | 3.47 (1.20) |
| Smoker^a^ | 0.50 (0.90) |
"""


SHARES = """| | Treated (n = 28), n (%) |
|---|---|
| Women^a^ | 12 (46%) |
"""


def test_a_share_in_doubt_says_what_is_wrong_and_the_doubt_apart() -> None:
    share = next(one for one in shares.table_shares(_grid(SHARES)) if shares.off(one))
    said = shares.described(share)
    assert said == ("n (%) 12 (46%): 12 of 28 is 42.9%, not 46; 46% is 12 of 26 (uncertain: the "
                    "row's label carries a footnote marker, and a note may give it another "
                    "denominator)")  # fmt: skip
    assert said.pattern == "{said} (uncertain: {why})"
    assert said.values["said"].pattern == "{said}; {percent}% is {count} of {low}"
    assert said.values["said"].values["said"].pattern == (
        "n (%) {share}: {count} of {over} is {gives}, not {percent}")
    assert isinstance(said.values["why"], Said)


def test_a_mean_in_doubt_says_the_doubt_apart_wherever_it_is_listed() -> None:
    report = audit.AuditReport(whole_numbers=("Score",), binary=("Smoker",))
    grid = _grid(NOTED)
    (off,) = audit._whole_number_means(report, HERE, [grid])
    assert off.message.pattern == "{said} (uncertain: {why})"
    assert off.message.values["said"].pattern == "{said}; it can be the mean of {of}"
    spreads.binary_means(report, HERE, [grid])
    report.binary_unfound = ["Drinker"]
    of_binary, unfound = spreads.items(report)
    assert of_binary.message.pattern == "{said} (uncertain: {why})"
    assert of_binary.message.values["said"].values["gives"].pattern == (
        "{ones} ones of {n} give the mean, and an SD of {sd}")
    assert unfound.message.values == {"label": "'Drinker'"}
    wide = _grid(NOTED.replace("n = 28", "n = 4000"))
    audit._whole_number_means(report, HERE, [wide])
    (open_,) = report.means_not_assessable
    _says(open_.message,
          "3.47 (1.20) of n = 4000 (uncertain: the row's label carries a footnote marker, and a "
          "note may give it another n)", "{said} (uncertain: {why})",
          said="3.47 (1.20) of n = 4000", why=granularity._NOTED_ROW)  # fmt: skip


@pytest.mark.parametrize(("table", "part", "opens", "inside"), [
    ("Table 2", "", "Table 2", "Table 2"),
    ("Table 2", "row", "Table 2's row", "Table 2's row"),
    ("", "", "This table", "this table"),
    ("", "column", "This table's column", "this table's column"),
])  # fmt: skip
def test_a_weighted_table_is_named_as_its_sentence_needs(table, part, opens, inside) -> None:
    share = next(one for one in shares.table_shares(_grid(SHARES)) if shares.off(one))
    by = asked.Weighted(table, part, "Weighted %")
    one = asked.asked_share(share, by, HERE, shares.described(share))
    assert one.message.startswith(f'{opens} says its shares are weighted ("Weighted %"). 12 (46%) '
                                  "is not 12 of 28 (43%). Is 46% the weighted share?")  # fmt: skip
    assert f'; {inside} says its shares are weighted ("Weighted %"): the author' in one.refereed
    assert one.message.values["shown"].pattern == "{count} of {over} ({percent}%)"
    named = one.message.values["table"]
    assert getattr(named, "pattern", None) == {
        "": None if table else "This table", "row": "{table}'s row", "column": "{table}'s column",
    }[part]  # fmt: skip


def test_a_table_s_total_and_a_column_past_its_n_say_their_numbers_apart() -> None:
    summed = _grid("| | Treated (n = 40) | Control (n = 50) | Total |\n|---|---|---|---|\n"
                   "| Women | 12 | 20 | 33 |\n")  # fmt: skip
    ((_line, said),) = margins.sums_off(summed)
    assert said == ("the 'Total' column, row 'Women', prints 33, and the 2 cells before it add up "
                    "to 32")  # fmt: skip
    assert said.pattern == "{of} prints {total}, and the {count} {parts} add up to {low}"
    assert said.values["low"] == 32 and said.values["parts"].pattern == "cells before it"
    more = _grid("| | Treated (n = 40) |\n|---|---|\n| Sex | |\n| Men | 21 (50.0%) |\n"
                 "| Women | 21 (50.0%) |\n")  # fmt: skip
    (one,) = margins.over_n(more)
    assert one.message.startswith("the categories of 'Sex' in column 'Treated (n = 40)' add up to "
                                  "42, ")  # fmt: skip
    assert one.message.values["total"] == 42 and one.message.values["n"] == 40
    assert ("allowance" in one.message.values) is bool(one.rounding)


def test_a_mean_of_skewed_data_and_a_row_passed_over_give_the_flag_and_the_row() -> None:
    report = audit.AuditReport(non_negative=("Weight",))
    grid = _grid("| | Treated (n = 40), mean (SD) |\n|---|---|\n| Weight, kg | 3.1 (9.9) |\n"
                 "| Weight change | 1.0 (4.0) |\n")  # fmt: skip
    found = audited_skew.non_negative_means(report, HERE, [grid], "")
    report.means_skewed = found or report.means_skewed
    said = [one.message for one in found]
    assert [one.pattern for one in said] == ["{spread}: {said}"]
    assert said[0].values["spread"] == "3.1 (9.9)"
    assert said[0].values["said"].values["sd"] == "9.9"
    (passed,) = report.non_negative_unread
    assert passed.message.pattern == "{flag} row {label}: not read, as {why}"
    assert passed.message.values["label"] == "'Weight change'"


# --- a flow of participants


def _flow(text: str) -> flows.Flow:
    return flows.read_flow(flows.markdown_lists(text, text)[0].items)


def test_a_flow_s_counts_are_values_of_what_is_wrong_and_of_what_is_noted() -> None:
    read = _flow("- Screened (n = 100)\n    - Too young (n = 10)\n- Randomised (n = 80)\n")
    (problem,) = read.problems
    _says(problem, "stage 1 (100) less its exclusions (10) is 90, and stage 2 is 80",
          "stage {stage} ({here}) less its exclusions ({exclusions}) is {left}, and stage {after} "
          "is {there}", stage=1, here=100, exclusions=10, left=90, after=2, there=80)  # fmt: skip
    (note,) = _flow("- Screened (n = 100)\n    - Too young (n = 10)\n- Assessed (n = 90)\n"
                    "- Randomised (n = 80)\n").notes  # fmt: skip
    _says(note, "stage 3 (80) is 10 fewer than stage 2 (90), and no exclusion is listed",
          "stage {after} ({there}) is {fewer} fewer than stage {stage} ({here}), and no exclusion "
          "is listed", after=3, there=80, fewer=10, stage=2, here=90)  # fmt: skip
    assert flow_problem([10, 12], [[]], [], False).values == {
        "after": 2, "there": 12, "stage": 1, "here": 10}  # fmt: skip


def test_a_flow_that_is_not_counted_and_one_drawn_in_boxes_give_their_pattern() -> None:
    report = audit.AuditReport()
    text = "- Screened (n = 100)\n    - Too young (n = 10)\n- Randomised (n = 80)\n"
    audit._flows(report, SimpleNamespace(path=HERE, lists=flows.markdown_lists(text, text),
                                         boxed=3))  # fmt: skip
    first, boxes = report.flow_notes
    assert first.message.pattern.startswith("{problem}; no heading over the list, nor the caption")
    assert first.message.values["problem"].values["left"] == 90
    assert boxes.message.values == {"count": 3}


# --- the displays


def test_a_display_s_finding_is_a_pattern_for_a_table_and_one_for_a_figure() -> None:
    text = ("As Table 2 shows. As Table 1 shows. As Figure 3 shows.\n\nTable 1. A.\n\nTable 2. B."
            "\n\nTable 3. C.\n\nFigure 1. D.\n\nFigure 2. E.\n")  # fmt: skip
    found = {one.code: one for one in displays.of_files({"main.md": text}, Path("x")).findings}
    said = {code: one.message for code, one in found.items()}
    order = next(one for one in said.values() if "is first cited before" in one)
    _says(order, "Table 2 is first cited before table 1",
          "Table {number} is first cited before table {expected}", number=2, expected=1)
    nothing = next(one for one in said.values() if "points at" in one)
    assert nothing == ("'Figure 3' points at figure 3, and the legends of the paper number its "
                       "figures 1 to 2")  # fmt: skip
    assert nothing.pattern.endswith("number its figures 1 to {count}")
    assert nothing.values["count"] == "2" and nothing.values["label"].values == {"number": 3}
    assert nothing.values["where"].pattern == "the paper"
    uncited = [one.message for one in displays.of_files({"main.md": text}, Path("x")).findings
               if "cited nowhere" in one.message]  # fmt: skip
    assert {one.pattern.split()[0] for one in uncited} == {"Table", "Figure"}
    odd = displays.of_files({"main.md": "As Table 1 shows.\n\nTable 1. A.\n\nTable 3. B.\n"},
                            Path("x")).notes  # fmt: skip
    assert [one.message for one in odd] == [
        "its table legends read 1, 3, not 1 to 2 once each, so its tables were not counted"]
    assert odd[0].message.values == {"numbers": [1, 3], "count": 2}


@pytest.mark.parametrize("kind", ["table", "figure"])
@pytest.mark.parametrize("supplementary", [True, False])
def test_a_latex_float_with_no_number_says_which_displays_were_left(kind, supplementary) -> None:
    said = displays._latex_note(kind, supplementary, True, HERE).message
    where = "its supplement" if supplementary else "it"
    which = f"supplementary {kind}s" if supplementary else f"{kind}s"
    assert said == (f"{where} has a {kind} that no float's `\\caption` numbers, so its {which} "
                    "were not counted")  # fmt: skip
    assert said.values["counted"].pattern == which


# --- a registration, a table at baseline, a statement


def test_a_registration_s_record_says_each_fact_apart() -> None:
    record = {"title": "A trial", "dates": {"registered": "2020-02-01",
                                            "study_start": "2019-01-01"},
              "sections": [{"role": "primary", "text": "Death"},
                           {"role": "primary", "text": "Stroke"}]}  # fmt: skip
    named = registration.Named("NCT01234567", CLINICALTRIALS, HERE, 4, "ctx", 3)
    said = registration.record_said(registration.Asked(named, record, "asked"))
    assert said == ('NCT01234567 (named 3 times): ClinicalTrials.gov holds it as "A trial", '
                    "registered 2020-02-01; its study started 2019-01-01; its primary outcome: "
                    "Death (and 1 more)")  # fmt: skip
    assert said.pattern == ("{number}: {held}, registered {registered}; its study started "
                            "{start}; {primary}")  # fmt: skip
    assert made_of(said)["values"]["primary"] == {
        "pattern": "its primary outcome: {outcome} (and {more} more)",
        "values": {"outcome": "Death", "more": 1}}  # fmt: skip
    other = registration.Named("ISRCTN12345678", ISRCTN, HERE, 4, "ctx", 1)
    assert "its recruitment start is given as {start}" in registration.record_said(
        registration.Asked(other, record, "asked")).pattern  # fmt: skip
    bare = registration.record_said(registration.Asked(other, {}, "asked"))
    assert bare.pattern == "{number}: {held}, registered {registered}; {primary}"
    assert bare.values["registered"].pattern == "on a date not given"


def test_a_column_of_p_values_at_baseline_gives_its_headers() -> None:
    one = baseline.Baseline(HERE, 3, "Baseline characteristics", ("P", "P value"))
    assert one.message.values["headers"] == "'P' and 'P value'"
    assert one.message.pattern.startswith("a table captioned as of baseline characteristics has a")
    read = baseline.BaselineRead("trial", 3, 1, [one], [Path("b/c.pdf")])
    unread = baseline.items(read)[-1].message
    _says(unread, f"c.pdf: {baseline.UNREAD}", "{file}: {note}", file="c.pdf", note=baseline.UNREAD)


def test_a_statement_s_finding_gives_the_statement_and_the_words() -> None:
    text = ("## Funding\n\nTo be added.\n\n## Data availability\n\nThe data will be deposited in "
            "Zenodo upon acceptance.\n")  # fmt: skip
    found = statements.notes(text, lambda at: (HERE, text.count("\n", 0, at) + 1, f"line {at}"))
    said = {one.message.pattern: one.message for one in found}
    pending = said["the {statement} says only that it is still to come: {text}"]
    assert pending.values["text"] == "'To be added.'"
    promised = said["the {statement} promises a deposit and names nothing to find it by: {text}"]
    assert promised.values["text"].startswith("'The data will be deposited")


# --- the outputs given, and what the commands give a front end


def test_an_output_that_was_not_read_gives_its_file_and_its_format(tmp_path) -> None:
    (tmp_path / "sub").mkdir()
    for name in ("sub/a.rds", "sub/b.rds", "sub/noext", "c.xlsx"):
        (tmp_path / name).write_bytes(b"\0\1")
    _values, _used, skipped = audit.load_backing(
        [tmp_path / "sub", tmp_path / "c.xlsx", tmp_path / "gone"])
    folder, alone, gone = skipped
    assert folder == ("sub/: 3 file(s) in formats the audit does not read: .rds (2), no "
                      "extension (1)")  # fmt: skip
    assert folder.values["count"] == 3
    assert made_of(folder)["values"]["kinds"][1]["values"]["kind"] == {
        "pattern": "no extension", "values": {}}  # fmt: skip
    assert alone.pattern == "{file}: {kind} is not a format the audit reads ({readable})"
    assert alone.values["readable"] == sorted(audit.BACKING_SUFFIXES)
    assert gone.pattern == "{path}: does not exist" and isinstance(gone.values["path"], str)
    assert not isinstance(gone.values["path"], Path)


PAPER = """# Abstract

We saw 12 (45%) of 40 patients.

# Results

Of them, 12 of 40 patients (45%) answered. The difference was large, t(20) = 2.10, p = 0.30.

| Characteristic | Treated (n = 40) |
|---|---|
| Women | 12 (45%) |
"""


def test_the_audit_s_json_gives_what_its_arithmetic_says_apart(tmp_path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(PAPER, encoding="utf-8")
    main(["audit", str(paper), "--json"])
    found = json.loads(capsys.readouterr().out)["findings"]
    share = next(one for one in found if one["message"].startswith("in Results, n (%) 12"))
    assert share["said"]["message"]["pattern"] == "in {section}, {share}"
    assert share["said"]["message"]["values"]["section"] == "Results"
    p = next(one for one in found if "and the text says P = 0.30" in one["message"])
    assert p["said"]["message"]["values"]["gives"]["values"]["statistic"] == "t(20) = 2.10"
