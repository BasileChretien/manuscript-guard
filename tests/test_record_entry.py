"""`manuscript-guard record`: an entry is written only where G7 would take it."""

from __future__ import annotations

import json
import shutil
import unicodedata
from pathlib import Path

import pytest
import yaml

from manuscript_guard import cli
from manuscript_guard.literature import recording

EXAMPLE = Path(__file__).resolve().parent.parent / "example"
LEDGER, PASSAGES = "literature/ledger.yaml", "literature/passages.yaml"
COHORT = "fictionalHepaticCohort2021"
QUOTE = "The crude incidence of drug-induced hepatic injury was 14 per 100 000 person-years."
VALUE = {"key": "cohort.incidence", "value": "14", "citekey": COHORT, "quote": QUOTE,
         "locator": "Results, paragraph 2"}  # fmt: skip


@pytest.fixture
def paper(tmp_path) -> Path:
    folder = tmp_path / "paper"
    shutil.copytree(EXAMPLE, folder, ignore=shutil.ignore_patterns("build", "__pycache__"))
    return folder


def _record(paper: Path, kind: str, **given) -> int:
    flags = [part for name, value in given.items()
             for part in ([f"--{name.replace('_', '-')}"] if value is True
                          else [f"--{name.replace('_', '-')}={value}"])]  # fmt: skip
    return cli.main(["record", kind, str(paper), *flags])


def _held(paper: Path, name: str, listed: str) -> list[dict]:
    return yaml.safe_load((paper / name).read_text(encoding="utf-8"))[listed]


def _failures(paper: Path, capsys) -> str:
    cli.main(["check", str(paper), "--json"])
    said = json.loads(capsys.readouterr().out)
    return "\n".join(f["code"] for f in said["findings"] if f["gate"] == "G7")


def test_a_value_is_added_after_what_the_ledger_held(paper, capsys) -> None:
    before = (paper / LEDGER).read_bytes()
    assert _record(paper, "value", **VALUE, unit="per 100 000 person-years") == 0
    assert "{{lit.cohort.incidence}}" in capsys.readouterr().out
    assert (paper / LEDGER).read_bytes().startswith(before)
    assert _held(paper, LEDGER, "entries")[-1] == {
        "key": "cohort.incidence", "value": 14, "display": "14",
        "unit": "per 100 000 person-years", "citekey": COHORT, "depth": "full-text",
        "source_file": f"sources/{COHORT}.txt", "locator": "Results, paragraph 2",
        "quote": QUOTE}  # fmt: skip


def test_check_finds_nothing_new_in_what_was_recorded(paper, capsys) -> None:
    before = _failures(paper, capsys)
    assert _record(paper, "value", **VALUE) == 0
    passage = {"sentence": _cited(paper, COHORT), "citekey": COHORT, "passage": QUOTE,
               "locator": "Results"}  # fmt: skip
    assert _record(paper, "passage", **passage) == 0
    capsys.readouterr()
    after = _failures(paper, capsys)
    assert sorted(set(after.split()) - set(before.split())) == []


def _cited(paper: Path, key: str) -> str:
    """A sentence of the manuscript that cites `key` and has no passage of it yet."""
    from manuscript_guard.checking.produce import cited_sentences
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.passages import citing_documents
    from manuscript_guard.literature.passages import statement_words

    project, _ = load_project(paper)
    held = {statement_words(one["sentence"]) for one in _held(paper, PASSAGES, "passages")}
    return next(one.text for one in cited_sentences(citing_documents(project))
                if key in one.keys and statement_words(one.text) not in held)  # fmt: skip


@pytest.mark.parametrize(("change", "why"), [
    ({"quote": "The incidence was 14 per 100 000 person-years in every region."},
     "does not appear in"),
    ({"value": "15"}, "does not appear in the quote"),
    ({"quote": "14 per 100 000"}, "shows only that the value is in the source"),
    ({"citekey": "nobody2020"}, "no copy of @nobody2020 is stored"),
    ({"key": "background.reported_incidence"}, "is in ledger.yaml already"),
    ({"key": "Not A Key"}, "does not match"),
    ({"value": "14", "display": "41"}, "but the value is 14"),
    ({"value": "15%", "display": "14"}, "is printed as it is"),
    ({"value": "2015-01", "display": "14"}, "is printed as it is"),
    ({"value": "14.3", "display": "14"}, "the quotation does not state 14.3"),
    ({"value": "14.3", "display": "<100"}, "does not appear in the quote"),
    ({"citekey": COHORT.lower()}, "is stored"),
    ({"citekey": f"{COHORT}.abstract"}, "is stored"),
])  # fmt: skip
def test_a_value_g7_would_not_take_is_not_written(paper, capsys, change, why) -> None:
    before = (paper / LEDGER).read_bytes()
    assert _record(paper, "value", **{**VALUE, **change}) == 2
    said = capsys.readouterr().err
    assert "nothing was recorded" in said and why in said
    assert (paper / LEDGER).read_bytes() == before


def test_a_key_that_names_the_abstract_s_file_is_no_work_s(paper, capsys) -> None:
    stored = paper / "literature/sources"
    shutil.copy(stored / f"{COHORT}.txt", stored / f"{COHORT}.abstract.txt")
    assert _record(paper, "value", **{**VALUE, "citekey": f"{COHORT}.abstract"}) == 2
    assert f"no copy of @{COHORT}.abstract is stored" in capsys.readouterr().err


def _with_text(paper, text: str) -> None:
    (paper / f"literature/sources/{COHORT}.txt").write_text(text, encoding="utf-8")


@pytest.mark.parametrize(("text", "value", "display", "stated"), [
    ("The risk was higher in the exposed group of the cohort (P <0.001).",
     "0.0004", "<0.001", False),
    ("The registry was closed to new entries in January 2015 in all of the regions.",
     "2015-01-17", "January 2015", False),
    ("The registry was closed to new entries on 17 January 2015 in all of the regions.",
     "2015-01-17", "January 2015", True),
    ("The registry held 41 200 reports of hepatic injury at the end of the study.",
     "41200", "41,200", True),
    ("The mean age at entry to the cohort was 54.0 years in both of the groups.",
     "54", "54.0", True),
])  # fmt: skip
def test_a_value_the_quotation_only_rounds_is_not_recorded(
        paper, text, value, display, stated) -> None:  # fmt: skip
    _with_text(paper, text)
    before = (paper / LEDGER).read_bytes()
    given = {**VALUE, "value": value, "display": display, "quote": text}
    assert _record(paper, "value", **given) == (0 if stated else 2)
    assert ((paper / LEDGER).read_bytes() == before) is not stated


CRUDE = "The crude incidence of hepatic injury was {} per 100 000 person-years."
MEAN = "The mean difference between the two groups was {} points at one year."
CLOSED = "The registry was closed to new entries {} in all of the regions."
RISK = "The risk was higher in the exposed group of the cohort (P {})."


@pytest.mark.parametrize(("text", "value", "display", "stated"), [
    # Part of a longer number.
    (CRUDE.format("14.3"), "14", None, False),
    (CRUDE.format("14,3"), "14", None, False),
    (CRUDE.format("14\N{MIDDLE DOT}3"), "14", None, False),
    (CRUDE.format("14\N{MIDDLE DOT}3"), "3", None, False),
    (CRUDE.format("14"), "100", None, False),
    ("The registry held 1,041 reports of hepatic injury at the end.", "1", None, False),
    ("The registry held 41 200 reports of hepatic injury at the end.", "41", None, False),
    ("The registry held 41 200 reports of hepatic injury at the end.", "200", None, False),
    ("The registry held 1,041,500 reports of hepatic injury at the end.", "1,041", None, False),
    (RISK.format("= 3.2 \N{MULTIPLICATION SIGN} 10\N{MINUS SIGN}9"), "3.2", None, False),
    (RISK.format("= 3.2e-9"), "3.2", None, False),
    (RISK.format("<1.5"), "<1", None, False),
    # A number without its sign, and a hyphen that is none.
    (MEAN.format("\N{MINUS SIGN}0.5"), "0.5", None, False),
    (MEAN.format("\N{EN DASH}0.5"), "0.5", None, False),
    (MEAN.format("- 0.5"), "0.5", None, False),
    (MEAN.format("\N{MINUS SIGN}1,041"), "1,041", None, False),
    ("The mean difference (95% CI) between the groups was -2.1 to -0.5 points.", "0.5", None,
     False),
    ("\u5e73\u5747\u5dee\u306f-0.5\u70b9\u3067\u3001\u4e21\u7fa4\u306e\u9593\u306b"
     "\u6709\u610f\u306a\u5dee\u306f\u8a8d\u3081\u3089\u308c\u306a\u304b\u3063\u305f\u3002",
     "0.5", None, False),
    ("The level of IL-6 in the serum rose in all of the patients.", "-6", None, False),
    # A limit taken for the number.
    (RISK.format("<0.001"), "0.001", None, False),
    (RISK.format("\N{LESS-THAN OR EQUAL TO} 0.001"), "0.001", None, False),
    # Two readings, so refused: the end of a range, or a number with its minus.
    (CRUDE.format("5 mg \N{EN DASH} 14 mg"), "14", None, False),
    # A limit in words is not read as one.
    (RISK.format("less than 0.001"), "0.001", None, True),
    # Round 4, whose forms a list of what may not stand there had missed.
    (RISK.format("= 3.2 \N{MULTIPLICATION SIGN} 10 \N{MINUS SIGN}9"), "3.2", None, False),
    (RISK.format("= 3.2 \N{DOT OPERATOR} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}"), "3.2",
     None, False),
    ("The mean difference in cost between the groups was \N{MINUS SIGN}\N{POUND SIGN}1,200 per "
     "patient.", "1200", None, False),
    ("The yearly income of the patients in this group was <$50,000 in 2015.", "50000", None, False),
    (CRUDE.format("41 +/- 3.1"), "3.1", None, True),
    ("The crude incidence of hepatic injury in the cohort was 14.3.12 It did not change.",
     "14.3", None, True),
    (RISK.format("< or = 0.05"), "0.05", None, False),
    ("The registry was closed to new entries on 03/04/2015 in all of the regions.",
     "2015-03-04", "2015", False),
    ("The registry was closed to new entries on 03/04/2015 in all of the regions.",
     "2015-04-03", "2015", False),
    ("The mean difference between the two groups was minus 0.5 points at one year.",
     "0.5", None, False),
    ("The level of IL\N{MINUS SIGN}6 in the serum rose in all of the patients of the group.",
     "-6", None, False),
    # What the quotation states as it is.
    ("The crude incidence of hepatic injury in the cohort was 14.", "14", None, True),
    ("The crude incidence was 14, and it did not change over the years.", "14", None, True),
    (CRUDE.format("14.0"), "14", None, True),
    (CRUDE.format("14.30"), "14.3", "14", True),
    (CRUDE.format("10-14"), "14", None, True),
    (CRUDE.format("14 (2.1,3.2)"), "2.1", None, True),
    (CRUDE.format("0.35**"), "0.35", None, True),
    (CRUDE.format("10 \N{EN DASH} 14"), "14", None, True),
    (CRUDE.format("10%\N{EN DASH}14%"), "14", None, True),
    (CRUDE.format("41 (SD \N{PLUS-MINUS SIGN}14)"), "14", None, True),
    (CRUDE.format("41 +/-14"), "14", None, True),
    (MEAN.format("\N{MINUS SIGN}0.5"), "-0.5", None, True),
    ("The mean difference (95% CI) between the groups was -2.1 to -0.5 points.", "-0.5", None,
     True),
    (RISK.format("<0.001"), "<0.001", None, True),
    (RISK.format("= 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT FOUR}"),
     "0.00032", "3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT FOUR}", True),
    ("The registry held 1,041 reports of hepatic injury at the end.", "1041", None, True),
    ("In 2015 200 patients of the registry had a hepatic injury.", "200", None, True),
    ("The reports \N{EM DASH} 14 in all \N{EM DASH} were sent by the pharmacists.", "14", None,
     True),
    # A date in any form a display may take, printed less exactly.
    (CLOSED.format("on 17 Jan 2015"), "2015-01-17", "Jan 2015", True),
    (CLOSED.format("on January 17th, 2015"), "2015-01-17", "2015", True),
    (CLOSED.format("on the 17th of January 2015"), "2015-01-17", "January 2015", True),
    (CLOSED.format("(31-Dec-2014 to 17JAN2015)"), "2015-01-17", "2015", True),
    (CLOSED.format("from 3\N{EN DASH}17 January 2015"), "2015-01-17", "January 2015", True),
    (CLOSED.format("on 17 Jan 2015"), "2015-01-07", "Jan 2015", False),
    (CLOSED.format("on 117 January 2015"), "2015-01-17", "January 2015", False),
    (CLOSED.format("in version 2.1 January 2015"), "2015-01-01", "2015", False),
])  # fmt: skip
def test_the_value_is_the_number_or_the_date_the_quotation_states(
        paper, text, value, display, stated) -> None:  # fmt: skip
    _with_text(paper, text)
    before = (paper / LEDGER).read_bytes()
    given = {**VALUE, "value": value, "quote": text} | ({"display": display} if display else {})
    assert _record(paper, "value", **given) == (0 if stated else 2)
    assert ((paper / LEDGER).read_bytes() == before) is not stated


#: Results as papers print them, and the numbers each states or does not (round 4 of #1206). Left
#: out are the seven that G7 itself refuses: the "0\N{MIDDLE DOT}53" of the Lancet, 9.1 of "9.10".
ORDINARY = [
    ("The hazard ratio for death was 0.53 (95% CI 0.42-0.66) in the exposed group.",
     "0.53 0.42 0.66 95", True),
    ("The hazard ratio for death was 0.53 (95% CI 0.42\N{EN DASH}0.66) in the exposed group.",
     "0.42 0.66", True),
    ("The hazard ratio was 0.53 [0.42, 0.66] in the group that was exposed.", "0.42 0.66", True),
    ("The hazard ratio was 0.53 (0.42,0.66) in the group that was exposed.", "0.42", True),
    ("The odds ratio, 2.3; 95% CI, 1.1 to 4.5; was higher in exposed patients.",
     "2.3 1.1 4.5", True),
    ("The odds ratio was 2.3 (1.1 - 4.5) in the patients who were exposed.", "1.1 4.5", True),
    ("The odds ratio was 2.3 (1.1 \N{EN DASH} 4.5) in the patients who were exposed.",
     "1.1 4.5", True),
    ("The mean age of the patients was 54 \N{PLUS-MINUS SIGN} 12 years at the entry.",
     "54 12", True),
    ("The mean age of the patients was 54\N{PLUS-MINUS SIGN}12 years at the entry.", "54 12", True),
    ("The mean age of the patients was 54.2 (12.1) years at the entry.", "54.2 12.1", True),
    ("Hepatic injury was seen in 12/45 patients (26.7%) of the exposed group.", "12 45 26.7", True),
    ("Hepatic injury was seen in 12 of 45 patients (27%) of the exposed group.", "12 45 27", True),
    ("The risk was higher in the exposed group of the cohort (P = 0.03).", "0.03", True),
    ("The risk was higher in the exposed group of the cohort (p=0.03).", "0.03", True),
    ("Patients aged 18-65 years were eligible for the study in all centres.", "18 65", True),
    ("Patients aged 18 to 65 years were eligible for the study in all centres.", "18 65", True),
    ("A total of 1,041 patients were included in the study in 2015.", "1041 2015", True),
    ("A total of 1 041 patients were included in the study in 2015.", "1041", True),
    ("A total of 10 000 patients were included in the study in 2015.", "10000", True),
    ("A total of 1041 patients were included in the study in 2015.", "1041", True),
    ("In 2015 412 reports of hepatic injury were received by the centre.", "2015 412", True),
    ("In 2015, 412 reports of hepatic injury were received by the centre.", "2015 412", True),
    ("The incidence rose to 14.3% in the last year of the study period.", "14.3", True),
    ("The incidence rose to 14.3 % in the last year of the study period.", "14.3", True),
    ("The temperature of the samples was kept at 4\N{DEGREE SIGN}C during the transport.",
     "4", True),
    ("The temperature of the samples was kept at \N{MINUS SIGN}20\N{DEGREE SIGN}C during the "
     "transport.", "-20", True),
    ("The mean change from baseline was -1.4 mmol/L in the treated group.", "-1.4", True),
    ("The mean change from baseline was \N{MINUS SIGN}1.4 (\N{MINUS SIGN}2.1 to "
     "\N{MINUS SIGN}0.7) in the group.", "-1.4 -2.1 -0.7", True),
    ("The mean change was \N{MINUS SIGN}1.4 (95% CI \N{MINUS SIGN}2.1, \N{MINUS SIGN}0.7) in "
     "the treated group.", "-2.1 -0.7", True),
    ("The mean change was -1.4 (95% CI -2.1--0.7) in the treated group.", "-2.1", True),
    ("The dose was 5 mg/kg given twice a day for a total of 14 days.", "5 14", True),
    ("The median follow-up was 3.5 years (IQR 2.1-5.6) in the whole cohort.", "3.5 2.1 5.6", True),
    ("The incidence was 14 per 100 000 person-years in the whole cohort.", "14 100000", True),
    ("The incidence was 14 per 100,000 person-years in the whole cohort.", "14 100000", True),
    ("There were 412 (58%) women and 298 (42%) men in the whole cohort.", "412 58 298 42", True),
    ("The reporting odds ratio was 13.42 (9.10 to 19.80) for hepatic events.", "13.42", True),
    ("The study enrolled n=412 patients in the 14 centres of the country.", "412 14", True),
    ("Results: 412 patients were enrolled between 2010 and 2015 in France.", "412 2010 2015", True),
    ("The ratio of women to men was 3:1 in the exposed group of the cohort.", "3 1", True),
    ("The risk was 3-fold higher and 14-year survival was lower in the group.", "3 14", True),
    ("The mean number of events was 2.4, 3.1 and 4.5 in the three groups.", "2.4 3.1 4.5", True),
    ("The cost was $1.5 million in the first year and \N{EURO SIGN}14 in the second.",
     "1.5 14", True),
    ("The concentration was 3.2 \N{MULTIPLICATION SIGN} 10\N{MINUS SIGN}9 mol/L in the samples "
     "of the group.", "3.2", False),
    ("The proportion was \N{GREATER-THAN OR EQUAL TO}14% in the exposed group of the whole "
     "cohort.", "14", False),
    ("The hazard ratio for death was 0\N{MIDDLE DOT}53 in the exposed group of patients.",
     "0 53", False),
    ("The incidence was 100.5 per year in the whole cohort of the patients.", "100 5 0.5", False),
    ("The mean change from baseline was \N{MINUS SIGN}1.4 in the treated group of patients.",
     "1.4", False),
    # Round 5.
    ("The mean difference in cost between the groups was \N{MINUS SIGN}USD 1,200 per patient.",
     "1200", False),
    ("The mean difference in cost between the groups was -EUR 1,200 per patient.", "1200", False),
    ("The yearly income of the patients in this group was <USD 50,000 in 2015.", "50000", False),
    ("The yearly income of the patients in this group was < US $50,000 in 2015.", "50000", False),
    ("The yearly income of the patients in this group was <US$50,000 in 2015.", "50000", False),
    ("The number of cells in each of the samples was 3.2 \N{PLUS-MINUS SIGN} 0.4 "
     "\N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} per litre.", "3.2", False),
    ("The number of cells in each of the samples was (3.2 \N{PLUS-MINUS SIGN} 0.4) "
     "\N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} per litre.", "3.2", False),
    ("The number of cells in each of the samples was 3.2 \N{PLUS-MINUS SIGN} 0.4 x 10^6 per "
     "litre.", "3.2", False),
    ("The number of cells in each of the samples was 3.2 (2.1-4.4) \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT SIX} per litre.", "3.2", False),
    ("The rate in each of the samples was 1.2\N{EN DASH}3.4 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} per year of follow-up.", "1.2", False),
    ("The dose given to each of the animals was 10 5 CFU in the first week.", "5", False),
    ("The mean change from baseline was \N{EN DASH} 0.5 points in the treated group.",
     "0.5", False),
    ("The mean change from baseline (%) was: \N{EN DASH} 0.5 in the treated group.", "0.5", False),
    ("The mean change from baseline was -.5 points in the treated group.", "0.5", False),
    ("The score fell by a mean of -14 points in the treated group of the trial.", "14", False),
    ("The incidence was 1.041.500 reports over the whole period of the study.", "1.041", False),
    ("The median of the patients was 54 (<65) years in the group of the trial.", "65", False),
    ("The hepatic enzymes were >3\N{MULTIPLICATION SIGN}ULN in the patients of the treated "
     "group.", "3", False),
    ("The hepatic enzymes rose to >=14 times the limit in the treated group.", "14", False),
    ("The hepatic enzymes rose to \N{GREATER-THAN OR EQUAL TO} 14 times the limit in the "
     "treated group.", "14", False),
    ("The patients were followed for up to 14 years after the first admission.", "14", True),
    ("The relative risk was 0.53 (P < 0.001) in the group that was exposed.", "0.53", True),
    ("The relative risk was 0.53, P < 0.001, in the group that was exposed.", "0.53", True),
    ("The relative risk was 0.53* in the group that was exposed to the drug.", "0.53", True),
    ("Hepatic injury occurred in 14 (3.4%) patients, and 2 died in hospital.", "14 3.4 2", True),
    ("Hepatic injury occurred in 14 patients (3.4%; 95% CI, 1.9%-5.6%) overall.",
     "14 3.4 1.9 5.6", True),
    ("Hepatic injury occurred in 3.4% (95% CI: 1.9%\N{EN DASH}5.6%) of the patients.",
     "3.4 1.9 5.6", True),
    ("The adjusted OR was 2.31 (95% CI=1.12\N{EN DASH}4.55; P=.03) in exposed patients.",
     "2.31 1.12 4.55", True),
    ("The mean (SD) age was 54.2 (12.1) years, and 412 (58%) were women.",
     "54.2 12.1 412 58", True),
    ("The mean\N{PLUS-MINUS SIGN}SD age was 54.2\N{PLUS-MINUS SIGN}12.1 years, and 412/710 "
     "(58%) were women.", "54.2 12.1 412 710 58", True),
    ("The estimated difference was 1.5 percentage points (\N{MINUS SIGN}0.4 to 3.4) overall.",
     "1.5 -0.4 3.4", True),
    ("The I\N{SUPERSCRIPT TWO} statistic was 43%, and Cochran's Q was 12.3 (df = 7) in all.",
     "43 12.3 7", True),
    ("The follow-up lasted 12 months; 1,041 (14.2%) patients were lost to it.",
     "12 1041 14.2", True),
    ("Among 2,345,678 inhabitants, 1,041 reports were received by the centres.",
     "2345678 1041", True),
    ("The kappa was 0.81; the sensitivity, 92.3%; and the specificity, 88.0%.", "0.81 92.3", True),
    ("Doses of 5, 10, and 20 mg/day were given to the patients of the trial.", "5 10 20", True),
    ("The affinity of the antibody for the receptor was 3.2.10\N{MINUS SIGN}9 mol/L in all.",
     "3.2", False),
    ("The plates were seeded with 1.5.105 cells per well on the first day.", "1.5", False),
    ("There was a trend towards a higher risk in this group (0.05 < P < 0.10).", "0.05", False),
    ("A normal weight was defined as 18 \N{LESS-THAN OR EQUAL TO} BMI < 25 in all of the "
     "centres.", "18", False),
    ("The mean difference (95% CI) \N{MINUS SIGN} 1.4 (\N{MINUS SIGN} 2.1 to \N{MINUS SIGN} "
     "0.7) favoured the drug.", "1.4", False),
    ("Hepatic injury was seen in 12(26.7%) patients of the exposed group.", "12 26.7", True),
    ("The mean age of the patients in the cohort was 54.2(12.1) years.", "54.2 12.1", True),
    ("The incidence in the whole of the cohort was 14.3[12] in that year.", "14.3", True),
    ("\u89e3\u6790\u306e\u5bfe\u8c61\u306f\u5168\u56fd\u306e\u75c5"
     "\u9662\u304b\u3089\u5831\u544a\u3055\u308c\u305f1\u4e07"
     "2000\u4f8b\u306e\u60a3\u8005\u3067\u3042\u3063\u305f\u3002", "2000", False),
    ("Patients aged > or = to 65 years were eligible in all of the centres.", "65", False),
    ("The risk was higher in the exposed group of the cohort (P &lt; 0.05).", "0.05", False),
    ("The affinity of the antibody for the receptor was 3.2 10\N{MINUS SIGN}9 M in all.",
     "3.2", False),
]  # fmt: skip


@pytest.mark.parametrize(("text", "values", "stated"), ORDINARY)
def test_the_numbers_of_an_ordinary_sentence(paper, text, values, stated) -> None:
    _with_text(paper, text)
    held = len(_held(paper, LEDGER, "entries"))
    for number, value in enumerate(values.split()):
        given = {**VALUE, "key": f"a.b{number}", "value": value, "quote": text}
        assert _record(paper, "value", **given) == (0 if stated else 2), value
    assert len(_held(paper, LEDGER, "entries")) - held == (len(values.split()) if stated else 0)


def test_only_the_marks_listed_may_stand_right_beside_a_number() -> None:
    """Every mark and numeral there is, so that one more taken is seen here. A letter may follow a
    number, as a unit does, and only a script written without spaces may put one before it."""
    from manuscript_guard.literature.sources import UNSPACED, normalise
    from manuscript_guard.literature.stated import states_number

    joined = [pair for _, blocks in UNSPACED for pair in blocks]
    marks = [c for c in map(chr, range(0x21, 0x10000))
             if unicodedata.category(c)[0] in "NPS" and normalise(c) == c
             and not any(low <= ord(c) <= high for low, high in joined)]  # fmt: skip
    assert len(marks) > 5000
    for shape, taken in (("was {}14 per", "\"$'(+=[{|"),
                         ("was 14{} per", "!\"$%'(),*-./:;?[]}|")):  # fmt: skip
        found = {c for c in marks if states_number(shape.format(c), ["14"], cells=False)}
        named = {unicodedata.name(c) for c in found if not c.isascii()}
        assert {c for c in found if c.isascii()} == set(taken), shape
        assert named == {"EURO SIGN", "POUND SIGN", "YEN SIGN", "PLUS-MINUS SIGN",
                         "IDEOGRAPHIC COMMA", "IDEOGRAPHIC FULL STOP"} | (
            {"LEFT CORNER BRACKET", "LEFT WHITE CORNER BRACKET"} if shape.startswith("was {}") else
            {"RIGHT CORNER BRACKET", "RIGHT WHITE CORNER BRACKET", "DEGREE SIGN", "RING ABOVE",
             "WHITE BULLET", "PER MILLE SIGN", "DAGGER", "DOUBLE DAGGER", "SECTION SIGN",
             "PILCROW SIGN"})  # fmt: skip


@pytest.mark.parametrize(("text", "value", "stated"), [
    ("14\N{VULGAR FRACTION ONE HALF} tablets", "14", False),
    ("14 \N{VULGAR FRACTION ONE HALF} tablets", "14", False),
    ("10\N{SUPERSCRIPT SIX} cells", "10", False), ("per 10 5 person-years", "10", False),
    ("3\N{KATAKANA MIDDLE DOT}14", "14", False), ("3\N{KATAKANA MIDDLE DOT}14", "3", False),
    ("was \N{EM DASH}0.5 points", "0.5", False), ("SMD\N{MINUS SIGN}0.5", "0.5", False),
    ("SMD-0.5", "0.5", False), ("-$1,200", "1200", False), ("US$1,200", "1200", True),
    ("\N{POUND SIGN}10-\N{POUND SIGN}14", "14", True), ("2.1 -3.2", "3.2", False),
    ("-2.1--0.7", "-0.7", True), ("-2.1--0.7", "0.7", False), ("max 10-14 days", "14", True),
    ("3.2 x 10-9", "9", False), ("3.2 x 10 -9", "-9", False), ("3.2e-9", "9", False),
    ("0.35** in all", "0.35", True), ("day-14 visit", "14", True), ("3.2E5", "3.2", False),
    ("10\N{WAVE DASH}14\u6b73", "14", True), ("10\N{WAVE DASH}14\u6b73", "10", True),
    ("\u7537\u6027\uff0c14\u540d", "14", True), ("\u5e73\u5747\u5dee\u306f\u22120.5\u70b9",
                                                                   "-0.5", True),
    ("OR 1.23, 95% CI 1.12-1.35, P = 3.2 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "1.23", True),
    ("OR 1.23, 95% CI 1.12-1.35, P = 3.2 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "1.35", True),
    ("P = 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}; OR = 1.23",
     "1.23", True),
    ("P = 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}; OR = 1.23",
     "10", False),
    ("P = 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}; OR = 1.23",
     "9", False),
    ("in 14 patients, 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} \N{PLUS-MINUS SIGN} 0.4 "
     "cells", "14", True),
    ("in 14 patients, 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} \N{PLUS-MINUS SIGN} 0.4 "
     "cells", "0.4", False),
    ("platelets (\N{MULTIPLICATION SIGN}10\N{SUPERSCRIPT NINE}/L) were 250 \N{PLUS-MINUS SIGN} "
     "60", "250", True),
    ("platelets (\N{MULTIPLICATION SIGN}10\N{SUPERSCRIPT NINE}/L) were 250 \N{PLUS-MINUS SIGN} "
     "60", "60", True),
    ("was 250 (\N{MULTIPLICATION SIGN}10\N{SUPERSCRIPT NINE}/L) in 14 patients", "250", False),
    ("was 3.2 (95% CI 2.1 to 4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX}", "3.2", False),
    ("was 3.2 (95% CI 2.1 to 4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX}", "2.1", False),
    ("was 3.2 (95% CI 2.1 to 4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX}", "4.4", False),
    ("were 3.2, 4.1 and 5.0 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} in all", "3.2", False),
    ("were 3.2, 4.1 and 5.0 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} in all", "4.1", False),
    ("in 412 (HR 0\N{MIDDLE DOT}53, 0\N{MIDDLE DOT}105\N{EN DASH}1\N{MIDDLE DOT}4)", "412", True),
    ("was 3.10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} in all", "3", False),
    ("was \N{MINUS SIGN} USD 1,200", "1200", False),
    ("was <Rs 500", "500", False),
    ("was USD 1,200", "1200", True),
    ("\u7537\u6027\uff0826.7\uff05\uff09\uff0c14\u540d", "14", True),
    ("\u7537\u6027\uff0826.7\uff05\uff09\uff0c14\u540d", "26.7", True),
    ("\u5831\u544a\u306f14\u4e07\u4ef6", "14", False),
    ("d.f. = 2, P = 0.06", "2", True),
    ("95% CI 1.09- 1.5) in", "1.09", True),
    ("95% CI 1.09- 1.5) in", "1.5", True),
    ("at 45\N{RING ABOVE} and 95\N{WHITE BULLET}C", "45", True),
    ("at 45\N{RING ABOVE} and 95\N{WHITE BULLET}C", "95", True),
    ("(95% CI)-1.4", "1.4", False),
    ("a ~14% rise", "14", False),
    ("a ~14% rise", "~14%", True),
    # Known gap: a power of ten that words part from the number it multiplies.
    ("3.2 in cases and 4.1 in controls \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX}", "3.2", True),
    # Round 6.
    ("(P = 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}, OR 1.23, "
     "95% CI 1.12\N{EN DASH}1.35)", "1.23", True),
    ("(P = 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}, OR 1.23, "
     "95% CI 1.12\N{EN DASH}1.35)", "1.12", True),
    ("P = 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} and OR "
     "1.23", "1.23", True),
    ("At P < 5 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT EIGHT}, 14 "
     "loci", "14", True),
    ("was 3.2 +/- 0.4 x 10(6) per litre", "3.2", False),
    ("was 3.2 +/- 0.4 x 10(6) per litre", "0.4", False),
    ("was 3.2 +/- 0.4 x 10(6) per litre", "10", False),
    ("was 3.2 +/- 0.4 x 10(6) per litre", "6", False),
    ("was 3.2 x 10(-9) in all", "3.2", False),
    ("was 3.2 x 10(-9) in all", "10", False),
    ("was 3.2 x 10(-9) in all", "9", False),
    ("\u5171\u7eb3\u5165 14 \u4e07\u4f8b", "14", False),
    ("1 \u4e07 2000 \u4f8b", "1", False),
    ("1 \u4e07 2000 \u4f8b", "2000", False),
    # Known gaps: numbers that stand by themselves and are refused, and a limit that is taken.
    ("began on May 10 2015 in all", "2015", False),
    ("was 14.3.10-12 It did not", "14.3", False),
    ("In 2015, 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} people", "2015", False),
    ("in non-CAD 14.3% of them", "14.3", False),
    ("weighed 60 \u5343\u514b in all", "60", False),
    ("from 10 % \N{EN DASH} 14 % of them", "14", False),
    ("was 5.7% \N{LESS-THAN OR EQUAL TO} HbA1c < 6.5%", "5.7", True),
])  # fmt: skip
def test_a_number_beside_another_mark(text, value, stated) -> None:
    from manuscript_guard.literature.stated import states_number

    assert states_number(text, [value], cells=False) is stated


@pytest.mark.parametrize(("row", "value", "stated"), [
    ("Mean age, years 54.2 51.1 <0.001", "54.2", True),
    ("Mean age, years 54.2 51.1 <0.001", "51.1", True),
    ("Mean age, years 54.2 51.1 < 0.001", "51.1", True),
    ("Mean age, years 54.2 51.1 <0.001", "0.001", False),
    ("rs7903146 T 1.37 (1.31-1.43) 3.2 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "1.37", True),
    ("rs7903146 T 1.37 (1.31-1.43) 3.2 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "1.31", True),
    ("rs7903146 T 1.37 (1.31-1.43) 3.2 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "1.43", True),
    ("rs7903146 T 1.37 (1.31-1.43) 3.2 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "3.2", False),
    ("rs7903146 T 1.37 (1.31-1.43) 3.2 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "10", False),
    ("Age, years 54.2 \N{PLUS-MINUS SIGN} 12.1 51.1 \N{PLUS-MINUS SIGN} 11.8 3.2 "
     "\N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "12.1", True),
    ("Age, years 54.2 \N{PLUS-MINUS SIGN} 12.1 51.1 \N{PLUS-MINUS SIGN} 11.8 3.2 "
     "\N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE}", "11.8", True),
    ("Age, median and range 12.5 10-15 13.1 11-16", "12.5", True),
    ("Age, median and range 12.5 10-15 13.1 11-16", "10", True),
    ("Age, median and range 12.5 10-15 13.1 11-16", "13.1", True),
    ("Age, median and range 12.5 10-15 13.1 11-16", "16", True),
    ("Cells 14 3.2 (2.1-4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} 15", "14", True),
    ("Cells 14 3.2 (2.1-4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} 15", "15", True),
    ("Cells 14 3.2 (2.1-4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} 15", "3.2", False),
    ("Cells 14 3.2 (2.1-4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} 15", "2.1", False),
    ("Cells 14 3.2 (2.1-4.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} 15", "4.4", False),
    ("Cells (3.2 \N{PLUS-MINUS SIGN} 0.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} "
     "15", "3.2", False),
    ("Cells (3.2 \N{PLUS-MINUS SIGN} 0.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} "
     "15", "0.4", False),
    ("Cells 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} \N{PLUS-MINUS SIGN} 0.4 "
     "15", "0.4", False),
    ("Rate 1.2\N{EN DASH}3.4 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} 15", "1.2", False),
    ("Rate 1.2\N{EN DASH}3.4 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} 15", "3.4", False),
    # Round 7.
    ("Rate 1.2 to 3.4 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} "
     "15", "1.2", False),
    ("Rate 1.2 \N{EN DASH} 3.4 \N{MULTIPLICATION SIGN} "
     "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} 15", "1.2", False),
    ("Rate 1.2~3.4 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} "
     "15", "1.2", False),
    ("Rate 1.2 to 3.4 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} "
     "15", "15", True),
    ("Cells 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} (2.1\N{EN DASH}4.4) "
     "15", "2.1", False),
    ("Cells 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} (2.1\N{EN DASH}4.4) "
     "15", "4.4", False),
    ("Cells 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} (0.4) 15", "0.4", False),
    ("Cells 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} (2.1\N{EN DASH}4.4) 15", "15", True),
    ("Kd, M 3.2 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} 15", "3.2", False),
    ("Kd, M 3.2 10^-9 15", "3.2", False),
    ("Kd, M 3.2 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} 15", "15", True),
    ("Kd, M 3.2* \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} "
     "15", "3.2", False),
    ("Kd, M 3.2\N{DAGGER} \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} "
     "15", "3.2", False),
    ("Cells 3.2 \N{PLUS-MINUS SIGN} 0.4* \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} "
     "15", "3.2", False),
    ("Cells 3.2/4.1 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} 15", "3.2", False),
    ("Cells 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} \N{PLUS-MINUS SIGN} 0.4 "
     "15", "15", True),
    ("rs7903146 T 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} 1.37 "
     "(1.31-1.43)", "1.37", True),
    ("rs7903146 T 3.2 \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT NINE} 1.37 "
     "(1.31-1.43)", "1.31", True),
    # Known gaps: a cell before a bracket that a power follows, or after a star, is refused.
    ("Cells 14 (3.2 \N{PLUS-MINUS SIGN} 0.4) \N{MULTIPLICATION SIGN} 10\N{SUPERSCRIPT SIX} "
     "15", "14", False),
    ("Mean age 54.2* 10(12) 8(9)", "12", False),
    ("Chloride 2.2* 101.5 8.1", "101.5", False),
    ("Chloride 2.2* 105 98", "105", False),
])  # fmt: skip
def test_a_cell_beside_another_of_a_table_s_row(row, value, stated) -> None:
    """A limit or a power of ten is of its own cell, and not of the one before or after it."""
    from manuscript_guard.literature.stated import states_number

    assert states_number(row, [value], cells=True) is stated


def test_a_quotation_cut_inside_a_number_is_taken_as_it_is_given(paper) -> None:
    """Known gap: G7 looks for the quotation's characters in the copy, and so does this."""
    _with_text(paper, MEAN.format("\N{MINUS SIGN}0.5"))
    quote = "0.5 points at one year"
    assert _record(paper, "value", **{**VALUE, "value": "0.5", "quote": quote}) == 0


def test_the_cells_of_a_table_s_row_are_numbers_apart(paper) -> None:
    text = "Drug-induced hepatic injury, all grades 14 200 - 35 10 7"
    _with_text(paper, f"Events Patients Deaths Cases Sites Years\n{text}\n")
    given = {**VALUE, "quote": text, "row": "Drug-induced hepatic injury, all grades"}
    for key, value, column in (("a.events", "14", "Events"), ("a.patients", "200", "Patients"),
                               ("a.cases", "35", "Cases"), ("a.sites", "10", "Sites"),
                               ("a.years", "7", "Years")):  # fmt: skip
        assert _record(paper, "value", **{**given, "key": key, "value": value},
                       column=column) == 0  # fmt: skip


def test_the_name_a_copy_is_filed_under_is_not_the_work_s_key(paper, capsys) -> None:
    given = {"key": "readus.experts", "value": "34", "locator": "section 4",
             "quote": "34 pharmacovigilance experts from academia, drug companies and "
             "regulatory agencies reached a consensus"}  # fmt: skip
    filed, key = "doi_10.3389_fphar.2024.1488725", "doi:10.3389/fphar.2024.1488725"
    assert _record(paper, "value", **given, citekey=filed) == 2
    assert f"is @{key}'s" in capsys.readouterr().err
    assert _record(paper, "value", **given, citekey=key) == 0
    assert _held(paper, LEDGER, "entries")[-1]["citekey"] == key


def test_a_date_may_be_printed_as_the_paper_prints_dates(paper) -> None:
    (paper / f"literature/sources/{COHORT}.txt").write_text(
        "The registry was closed to new entries on 1 January 2015 in all of the regions.",
        encoding="utf-8")  # fmt: skip
    given = {**VALUE, "value": "2015-01-01", "display": "1 January 2015",
             "quote": "The registry was closed to new entries on 1 January 2015"}  # fmt: skip
    assert _record(paper, "value", **given) == 0
    assert _held(paper, LEDGER, "entries")[-1]["display"] == "1 January 2015"


def test_a_passage_is_written_under_the_sentence_as_the_manuscript_has_it(paper) -> None:
    sentence = _cited(paper, COHORT)
    before = (paper / PASSAGES).read_bytes()
    assert _record(paper, "passage", sentence=sentence.upper(), citekey=COHORT, passage=QUOTE,
                   locator="Results") == 0  # fmt: skip
    assert (paper / PASSAGES).read_bytes().startswith(before)
    assert _held(paper, PASSAGES, "passages")[-1] == {
        "sentence": " ".join(sentence.split()), "citekey": COHORT, "passage": QUOTE,
        "locator": "Results"}  # fmt: skip


@pytest.mark.parametrize(("change", "why"), [
    ({"sentence": "No such sentence stands in this paper."}, "`manuscript-guard passages --json`"),
    ({"citekey": "fictionalClassSignal2019", "other": True}, "does not cite"),
    ({"passage": "The incidence rose in every region of the country."}, "is not in the stored"),
    ({"passage": "The crude incidence"}, "shows only that they are somewhere"),
])  # fmt: skip
def test_a_passage_g7_would_not_take_is_not_written(paper, capsys, change, why) -> None:
    sentence = _cited(paper, COHORT)
    if change.pop("other", False):
        sentence = next(one["sentence"] for one in _held(paper, PASSAGES, "passages")
                        if one["citekey"].startswith("doi:"))  # fmt: skip
    before = (paper / PASSAGES).read_bytes()
    given = {"sentence": sentence, "citekey": COHORT, "passage": QUOTE, "locator": "Results",
             **change}  # fmt: skip
    assert _record(paper, "passage", **given) == 2
    assert why in capsys.readouterr().err
    assert (paper / PASSAGES).read_bytes() == before


def test_a_copy_beside_the_work_s_abstract_is_not_the_abstract(paper, capsys) -> None:
    (paper / f"literature/sources/{COHORT}.abstract.txt").write_text("Short.", encoding="utf-8")
    assert _record(paper, "value", **VALUE, abstract_only=True) == 2
    assert f"stored apart, in {COHORT}.abstract.txt" in capsys.readouterr().err
    assert _record(paper, "value", **VALUE) == 0
    assert f"from sources/{COHORT}.txt (the full text)" in capsys.readouterr().out


def test_the_same_passage_is_not_recorded_twice(paper, capsys) -> None:
    given = {"sentence": _cited(paper, COHORT), "citekey": COHORT, "passage": QUOTE,
             "locator": "Results"}  # fmt: skip
    assert _record(paper, "passage", **given) == 0
    held = (paper / PASSAGES).read_bytes()
    assert _record(paper, "passage", **given) == 2
    assert "is recorded already" in capsys.readouterr().err
    assert (paper / PASSAGES).read_bytes() == held


def test_a_work_with_no_stored_copy_has_no_passage_recorded(paper, capsys) -> None:
    given = {"sentence": _cited(paper, COHORT), "citekey": COHORT, "passage": QUOTE,
             "locator": "Results"}  # fmt: skip
    (paper / f"literature/sources/{COHORT}.txt").unlink()
    assert _record(paper, "passage", **given) == 2
    assert "could not be checked" in capsys.readouterr().err


def test_what_a_person_says_is_no_part_of_an_entry() -> None:
    """Who judged a passage, and how: no option gives either, and neither does attested.yaml."""
    from manuscript_guard.serve import arguments

    sub = next(a for a in cli.build_parser()._actions if a.dest == "command")
    options = set(arguments.schema_of(sub.choices["record"])["properties"])
    assert not options & {"support", "judged_by", "judged_on", "attested_by", "statement"}
    assert "attested.yaml" in recording.__doc__


def test_an_entry_that_is_not_whole_says_what_it_lacks(paper, capsys) -> None:
    assert _record(paper, "value", citekey=COHORT, locator="p. 1", sentence="x") == 2
    said = capsys.readouterr().err
    assert "--key is needed; --value is needed; --quote is needed" in said
    assert "--sentence is not part of a value" in said


@pytest.mark.parametrize(("text", "value"), [
    ("14", 14), ("14.0", 14.0), ("-0.5", -0.5), ("0.50", 0.5), ("41 200", "41 200"),
    ("1,234", "1,234"), ("007", "007"), ("<0.001", "<0.001"), ("12 of 40", "12 of 40"),
])  # fmt: skip
def test_a_number_is_one_only_where_it_can_be_read_one_way(text, value) -> None:
    read = recording._number_or_words(text)
    assert (read, type(read)) == (value, type(value))


def test_the_first_entry_of_a_list_init_left_empty_and_of_no_file(tmp_path) -> None:
    for text in ("schema: manuscript-guard/ledger/1\n\n# A comment.\nentries: []\n",
                 "schema: manuscript-guard/ledger/1\r\nentries: []",
                 "schema: manuscript-guard/ledger/1\r\nentries: []\r\n",
                 "schema: manuscript-guard/ledger/1\nentries: []  # none yet\n",
                 None):  # fmt: skip
        path = tmp_path / "ledger.yaml"
        path.unlink(missing_ok=True)
        if text is not None:
            path.write_bytes(text.encode())
        recording._append(path, "ledger", "entries", {"key": "a.b", "quote": "x: 'y' # z"})
        assert yaml.safe_load(path.read_bytes()) == {
            "schema": "manuscript-guard/ledger/1",
            "entries": [{"key": "a.b", "quote": "x: 'y' # z"}]}  # fmt: skip
        if text is not None:
            assert path.read_bytes().startswith(text.encode()[: text.index("[") - 1])
            assert (b"\r\n- " in path.read_bytes() or b"\r\n  - " in path.read_bytes()) == (
                "\r\n" in text)  # fmt: skip


def test_the_literature_folder_may_stand_anywhere(paper, tmp_path, capsys) -> None:
    shutil.move(paper / "literature", tmp_path / "shared")
    settings = paper / "paper.yaml"
    text = settings.read_text(encoding="utf-8")
    assert "\npaths:\n" not in text
    settings.write_text(f"{text}\npaths:\n  literature: {(tmp_path / 'shared').as_posix()}\n",
                        encoding="utf-8")  # fmt: skip
    assert _record(paper, "value", **VALUE) == 0
    assert (tmp_path / "shared" / "ledger.yaml").as_posix() in capsys.readouterr().out


def test_a_file_whose_list_is_not_at_its_end_is_left_as_it_was(tmp_path) -> None:
    path = tmp_path / "ledger.yaml"
    text = "entries:\n  - {key: a.b}\nschema: manuscript-guard/ledger/1\n"
    path.write_bytes(text.encode())
    with pytest.raises(recording.NotRecorded, match="add it there by hand"):
        recording._append(path, "ledger", "entries", {"key": "c.d"})
    assert path.read_bytes() == text.encode()


def test_an_abstract_is_said_to_be_one(paper, capsys) -> None:
    given = {**VALUE, "citekey": "fictionalClassSignal2019", "key": "signal.ror", "value": "2.6",
             "quote": "A signal was detected for the class as a whole (ROR 2.6, 95% CI 2.1-3.2).",
             "locator": "Abstract"}  # fmt: skip
    # The ledger says of that copy already that it is the abstract alone.
    assert _record(paper, "value", **given) == 0
    assert _held(paper, LEDGER, "entries")[-1]["depth"] == "abstract-only"
    assert "(the abstract alone)" in capsys.readouterr().out
    assert _record(paper, "value", **VALUE, abstract_only=True) == 0
    assert _held(paper, LEDGER, "entries")[-1]["depth"] == "abstract-only"
    stored = paper / "literature/sources"
    (stored / "fictionalClassSignal2019.txt").rename(
        stored / "fictionalClassSignal2019.abstract.txt")  # fmt: skip
    assert _record(paper, "value", **{**given, "key": "signal.again"}) == 0
    last = _held(paper, LEDGER, "entries")[-1]
    assert (last["depth"], last["source_file"]) == (
        "abstract-only", "sources/fictionalClassSignal2019.abstract.txt")  # fmt: skip
