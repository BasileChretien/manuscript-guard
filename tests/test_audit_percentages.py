"""A percentage of the paper that the outputs hold as a proportion (`auditing/percentages.py`,
#888): found, listed apart and named for what it is, and not counted by `--strict`."""

from __future__ import annotations

import json
import random
from decimal import Decimal
from pathlib import Path

import pytest

from manuscript_guard.audit import audit, measure_discrimination, normalise_number, render
from manuscript_guard.auditing.percentages import Percentages, Worth, measure, typed_after
from manuscript_guard.auditing.report import MEMBERSHIP, as_json, items
from manuscript_guard.cli import main


def _audited(tmp_path: Path, prose: str, stored: dict[str, object], name: str = "paper.md"):
    (tmp_path / "outputs").mkdir(exist_ok=True)
    (tmp_path / "outputs" / "out.json").write_text(json.dumps(stored), encoding="utf-8")
    paper = tmp_path / name
    paper.write_text(prose, encoding="utf-8")
    return audit([paper], [tmp_path / "outputs"])


@pytest.mark.parametrize(("printed", "stored", "of"), [
    # The issue's own: what the paper prints, and the proportion the outputs hold.
    ("38%", 0.382, "0.382"),
    ("43%", 0.43, "0.43"),
    ("76.0%", 0.76, "0.76"),
    ("51.6%", 16 / 31, "0.5161290323"),
    ("38.2%", 0.382, "0.382"),
    ("100%", 1.0, "1"),
    ("100%", 0.998, "0.998"),
    ("0.1%", 0.0009, "0.0009"),
    ("0.003%", 3.12e-05, "3.12e-05"),
    # The sign a space from it, or a mark behind it.
    ("38 %", 0.382, "0.382"),
    ("38\N{NO-BREAK SPACE}%", 0.382, "0.382"),
    ("**38%**", 0.382, "0.382"),
    ("**38** %", 0.382, "0.382"),
    ("**38**%", 0.382, "0.382"),
    ("38%†", 0.382, "0.382"),
    ("≈38%", 0.382, "0.382"),
    # A stale one, one printed to places the proportion does not have, or in excess of it.
    ("39%", 0.382, None),
    ("38.0%", 0.382, None),
    ("38.21%", 0.382, None),
    ("138%", 0.382, None),
    # A comma is a decimal one in a percentage of at most 100, and not read as a point.
    ("3,8%", 0.38, None),
    ("0,5%", 0.05, None),
    ("3,8%", 0.038, None),
    ("-38%", 0.382, None),
    # No percent sign is typed, or another word's is.
    ("38", 0.382, None),
    ("38‰", 0.382, None),
    ("38 percent", 0.382, None),
    # The number stored is no proportion.
    ("140%", 1.4, None),
    ("38%", 382, None),
])  # fmt: skip
def test_a_percentage_is_found_as_a_proportion_s(
    tmp_path: Path, printed: str, stored: float, of: str | None
) -> None:
    report = _audited(tmp_path, f"The share was {printed} of them.\n", {"share": stored})
    assert [found for _c, found in report.as_percentage] == ([] if of is None else [of])
    assert len(report.unmatched) == (of is None)
    assert report.matched == [] and report.rounded == []


def test_a_latex_paper_s_percentage_is_found_so(tmp_path: Path) -> None:
    """With its sign against it, after a space of TeX's, and in maths; a comment's is none."""
    tex = ("\\documentclass{article}\\begin{document}\nThe share was 38\\% of them, or "
           "27\\,\\% in some, 26~\\% and $25\\%$, but 23 % a comment\n\\end{document}\n")
    stored = {"a": 0.382, "b": 0.27, "c": 0.26, "d": 0.25, "e": 0.23}
    report = _audited(tmp_path, tex, stored, "paper.tex")
    assert [of for _c, of in report.as_percentage] == ["0.382", "0.27", "0.26"]
    assert [c.text for c in report.unmatched] == ["25%", "23"]


def _latex(body: str) -> str:
    return f"\\documentclass{{article}}\\begin{{document}}\n{body}\n\\end{{document}}\n"


@pytest.mark.parametrize("typed", [
    "3{,}8\\%", "$3{,}8\\,\\%$", "$3{,}8$\\%", "3{.}8\\%", "$3\\cdot8\\%$", "$3 \\cdot 8\\%$",
    "3$\\cdot$ 8\\%", "$3\\mathord{,}8\\%$", "3\\mbox{,}8\\%", "3\\textbf{8}\\%", "$3{,} 8\\%$",
    "$3\\,\\cdot\\,8\\%$", "$3{\\cdot} 8\\%$", "$3\\cdot{} 8\\%$", "$-$8\\%", "$-$ 8\\%",
    "$- 8\\%$",
    "$-\\,8\\%$", "$\\Delta = - 8\\%$", "$-$\\,8\\%", "$-$~8\\%", "\\(-\\) 8\\%", "\\textminus8\\%",
    "\\textminus 8\\%", "\\textendash 8\\%", "- 8\\%", "-(8\\%)", "$- (8\\%)$", "x$-$8\\%",
    "3{,}% no\n8\\%",
    "\\(8\\%\\)", "3\\, 8\\%", "3~8\\%", "<8\\%", "$8\\%$", "\\textbf{8\\%}", "n=3, 8\\%", "`8\\%'",
])  # fmt: skip
def test_a_latex_percentage_not_in_plain_text_is_reported(tmp_path: Path, typed: str) -> None:
    """LaTeX prints a number closed up to what stands before its markup, 3 and 8 in 3{,}8, in
    more spellings than can be named (rounds 2 to 4 of #914; Basile, 2026-12-01)."""
    paper = _latex(f"It was {typed} then.")
    report = _audited(tmp_path, paper, {"k": 3, "p": 0.08, "q": 0.038}, "paper.tex")
    assert report.as_percentage == []
    assert "8" in [c.text.strip("-(<~`'%$\\") for c in report.unmatched]


@pytest.mark.parametrize("typed", [
    "about 38\\%", "approx. 38\\%", "in all, 38\\%", "about~38\\%", "about~(38\\%)", "12 (38\\%)",
    "12~[38\\%]", "12 & 38\\%", "x & (38\\%)", "about\n38\\%", "well-known 38\\,\\%",
    "about 38 \\%", "(about 38\\%)",
])  # fmt: skip
def test_a_latex_percentage_in_plain_text_is_found_so(tmp_path: Path, typed: str) -> None:
    report = _audited(tmp_path, _latex(f"It was {typed} then."), {"n": 12, "p": 0.382}, "paper.tex")
    assert [of for _c, of in report.as_percentage] == ["0.382"]


def test_a_latex_percentage_that_opens_its_text_is_reported(tmp_path: Path) -> None:
    tex = tmp_path / "paper.tex"
    tex.write_text("\\documentclass{article}\\begin{document}38\\% died.\\end{document}", "utf-8")
    (tmp_path / "out.json").write_text('{"p": 0.382}', encoding="utf-8")
    assert audit([tex], [tmp_path / "out.json"]).as_percentage == []


def test_a_decimal_comma_is_no_bound_of_an_interval_found_so(tmp_path: Path) -> None:
    """A known gap: one typed with a comma is reported, 0.038 and 0.045 stored or 0.38."""
    for stored in ({"a": 0.38, "b": 0.45}, {"a": 0.038, "b": 0.045}):
        report = _audited(tmp_path, "It was 3,8–4,5% then.\n", stored)
        assert report.as_percentage == [] and len(report.unmatched) == 1


def test_an_interval_is_found_so_only_where_each_bound_is(tmp_path: Path) -> None:
    prose = "It was 27-38% then, 27-39% later, and 27%-38% at last.\n"
    report = _audited(tmp_path, prose, {"low": 0.271, "high": 0.382})
    assert [(c.text, of) for c, of in report.as_percentage] == [
        ("27-38%", "0.271 and 0.382"), ("27%-38%", "0.271 and 0.382"),
    ]  # fmt: skip
    assert [c.text for c in report.unmatched] == ["27-39%"]


def test_the_proportion_named_is_the_nearest(tmp_path: Path) -> None:
    stored = {"a": 0.376, "b": 0.381, "c": 0.384}
    report = _audited(tmp_path, "The share was 38%.\n", stored)
    assert [of for _c, of in report.as_percentage] == ["0.381"]


@pytest.mark.parametrize("stored", [0.95, 0.31])
@pytest.mark.parametrize("prose", [
    # A comment on issue #890, by LUgABeEEE, and the other wording it named.
    "# Results\n\nConfidence intervals are 95% paired bootstrap over queries.\n",
    "# Results\n\nThe 95% intervals overlap.\n",
])
def test_a_confidence_level_is_set_aside_and_never_a_percentage(
    tmp_path: Path, prose: str, stored: float
) -> None:
    """A level of the paper's intervals is a convention: found nowhere, neither as a
    percentage of a proportion the outputs happen to hold, 0.95, nor as a number in no
    output where they hold none."""
    report = _audited(tmp_path, prose, {"n": stored})
    assert report.as_percentage == [] and report.unmatched == [], render(report)
    assert report.classified == 1


def test_a_match_and_a_rounding_are_found_before_a_percentage(tmp_path: Path) -> None:
    prose = "The share was 38%, then 52%, then 64%.\n"
    stored = {"a": 38, "b": 0.38, "c": 51.6, "d": 0.516, "e": 0.64}
    report = _audited(tmp_path, prose, stored)
    assert [c.text for c in report.matched] == ["38%"]
    assert [c.text for c in report.rounded] == ["52%"]
    assert [c.text for c, _of in report.as_percentage] == ["64%"]


def test_a_number_of_a_line_read_as_a_reference_entry_is_never_found_so(tmp_path: Path) -> None:
    entry = "Smith J, Doe A. A study of 38% of people. Journal of Things 2019; 12: 45-52."
    report = _audited(tmp_path, f"The gain was 4.5 points.\n\n{entry}", {"a": 0.382, "e": 4.5})
    assert report.as_percentage == []
    assert "38%" in [c.text for c in report.reference_like]


def test_it_is_said_apart_and_never_counted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every place the audit says its numbers: the header, the list, the summary, `--json`,
    the PDF's tile, a referee's draft, and the exit code of `--strict`."""
    from manuscript_guard.auditing.draft import _checks_of_audit
    from manuscript_guard.auditing.summary import LOOK, standings

    report = _audited(tmp_path, "It was 38% of 412, the fall 9.91.\n", {"a": 0.382, "n": 412,
                                                                       "b": 9.91})  # fmt: skip
    worth = measure_discrimination(report.backing_values)
    shown = render(report, worth)
    assert ("2 found in the outputs, 1 found only as a percentage of a proportion there, 0 not "
            "found.") in shown, shown  # fmt: skip
    assert "38%, found only as a percentage of 0.382" in shown, shown
    assert "FOUND ONLY AS A PERCENTAGE" in shown and "not counted by --strict" in shown
    assert "2 numbers found in the outputs, 1 only as a percentage, 0 not found" in shown, shown
    said = json.loads(as_json(report, worth))
    counts = said["counts"]
    assert (counts["matched"], counts["found_only_as_a_percentage"], counts["not_found"]) == (
        2, 1, 0)  # fmt: skip
    assert counts["numbers"] == 3 + counts["classified"]
    found = [item for item in items(report) if item.code == "found-only-as-a-percentage"]
    assert [item.counted for item in found] == [False]
    assert "percentage of 0.382" in found[0].message
    assert standings(report)[MEMBERSHIP] == LOOK
    draft = [row for row in _checks_of_audit(report, items(report)) if "outputs" in row[0]]
    assert draft == [("Numbers against the outputs", "3 numbers looked for among 1 output", 1)]
    code = main(["audit", str(tmp_path / "paper.md"), "--against", str(tmp_path / "outputs"),
                 "--strict"])  # fmt: skip
    assert code == 0, capsys.readouterr().out


def test_what_it_is_worth_is_measured_where_one_is_listed(tmp_path: Path) -> None:
    """A hundred proportions at full precision hold most whole percentages, and few of one
    decimal: the report says so beside them, and nothing where none is listed."""
    draw = random.Random(3)
    stored = {"p": [draw.random() for _ in range(100)]}
    report = _audited(tmp_path, "The share was 38%.\n", stored)
    assert len(report.as_percentage) == 1
    share = measure(report.percentages)
    assert 0.55 < share.whole < 0.7 and 0.085 < share.one_decimal < 0.105
    worth = measure_discrimination(report.backing_values)
    shown = render(report, worth)
    assert "What a percentage is worth here" in shown
    assert "A whole percentage found so means almost nothing here" in shown, shown
    said = json.loads(as_json(report, worth))["what_a_percentage_is_worth"]
    assert said["whole_percentages"] == share.whole
    assert said["one_decimal_percentages"] == share.one_decimal
    none = _audited(tmp_path, "The share was 0.5.\n", {"p": 0.5})
    assert "What a percentage is worth" not in render(none, worth)
    assert "what_a_percentage_is_worth" not in json.loads(as_json(none, worth))


def test_few_proportions_say_that_a_percentage_carries_information() -> None:
    assert measure(Percentages.of({"0.382", "412"})).verdict().startswith("Percentages found so")
    assert measure(Percentages.of(set())).whole == 0.0
    many = Percentages.of({f"0.{n}" for n in range(1000, 10000, 7)})
    assert measure(many).one_decimal > 0.5
    assert "of one decimal" in measure(many).verdict()
    half = Worth(whole=0.99, one_decimal=0.39).verdict()
    assert half.endswith("One of one decimal is weak evidence."), half
    assert "one decimal" not in Worth(whole=0.6, one_decimal=0.1).verdict()
    assert "one decimal" in Worth(whole=0.4, one_decimal=0.39).verdict()
    assert "one decimal" not in Worth(whole=0.4, one_decimal=0.1).verdict()
    weak = Percentages.of({f"0.{n}01" for n in range(10, 40)})
    assert measure(weak).verdict() == "A whole percentage found so is weak evidence."


# --------------------------------------------------------------------- what stays a limit


def test_a_stale_percentage_that_is_another_proportion_s_is_found_so(tmp_path: Path) -> None:
    """A known gap: nothing says which proportion a percentage is, nor that the 0.382 stored
    is no 0.382%."""
    report = _audited(tmp_path, "The share was 38%.\n", {"share": 0.41, "r_squared": 0.382})
    assert [of for _c, of in report.as_percentage] == ["0.382"]


def test_a_stored_number_s_own_percent_sign_is_not_read(tmp_path: Path) -> None:
    """A known gap: 0.4% in a log is the number 0.4, and "40%" is found as a percentage of it."""
    (tmp_path / "out.txt").write_text("recurrence 0.4%", encoding="utf-8")
    paper = tmp_path / "paper.md"
    paper.write_text("The rate was 40%.\n", encoding="utf-8")
    report = audit([paper], [tmp_path / "out.txt"])
    assert [of for _c, of in report.as_percentage] == ["0.4"]


def test_a_percentage_under_a_column_s_percent_sign_or_in_words_is_not_found_so(
    tmp_path: Path,
) -> None:
    """A known gap: only a percent sign typed at the number says it is a percentage."""
    table = ("| Group | Dead, % |\n|---|---|\n| A | 38.2 |\n\nThe share was 38.2 percent, "
             "38.2 per cent.\n")  # fmt: skip
    report = _audited(tmp_path, table, {"share": 0.382})
    assert report.as_percentage == [] and len(report.unmatched) == 3


@pytest.mark.parametrize("printed", ["1.4M", "1.4 million", "1400k", "0.0014B"])
def test_a_magnitude_is_not_read(tmp_path: Path, printed: str) -> None:
    """A known gap, the author's choice (2026-11-30): M is molar, K a kelvin, B a label."""
    report = _audited(tmp_path, f"It held {printed} judgments.\n", {"n": 1400000})
    assert report.matched == [] and report.rounded == [] and report.as_percentage == []
    assert len(report.unmatched) == 1


# ----------------------------------------------------------------------- the lookup alone


@pytest.mark.parametrize(("text", "source", "typed"), [
    ("38%", "38%", True),
    ("38%†", "38%†", True),
    ("38", "38 %.", True),
    ("38", "38 % of", True),
    ("38", "38 of 90%", False),
    ("38", "38 %d", False),
    ("38", "38\n%", False),
    ("38", "38 \x00%\x00", True),
    ("38", "38** %", True),
    ("38", "38****%", False),
    ("38", "38 \x00\x00\x00\x00%", False),
    ("38%-fold", "38%-fold", False),
])  # fmt: skip
def test_the_sign_is_typed_at_the_number(text: str, source: str, typed: bool) -> None:
    assert typed_after(text, source, len(text)) is typed


@pytest.mark.parametrize("printed", [
    "1e-999999999", "1e999999999", "0." + "1" * 5000, "9" * 5000, "NaN", "Infinity", "-", "abc",
], ids=lambda printed: printed[:12])  # fmt: skip
def test_a_number_of_absurd_size_is_a_percentage_of_nothing(printed: str) -> None:
    assert Percentages.of({"0.384", "0.516", "1", "0"}).proportion(printed) is None


@pytest.mark.parametrize("seed", range(20))
def test_a_percentage_is_a_hundred_times_its_proportion_to_the_places_printed(seed: int) -> None:
    """By the definition, over every proportion: it is the percentage, or agrees with it to
    the places printed and has more of them."""
    from manuscript_guard.auditing.abstract import agree

    draw = random.Random(seed)
    stored = {normalise_number(f"{draw.random():.{draw.randint(1, 6)}f}") for _ in range(25)}
    stored |= {normalise_number(f"{draw.uniform(1.1, 90):.3f}") for _ in range(10)}
    percentages = Percentages.of(stored)
    hundred = {format((Decimal(one) * 100).normalize(), "f"): one
               for one in stored if float(one) <= 1}  # fmt: skip
    for _ in range(200):
        near = float(draw.choice(sorted(hundred))) + draw.choice((0, 0, 0.5, -0.5, 0.05, 1))
        printed = f"{max(near, 0):.{draw.randint(0, 4)}f}"
        places = len(printed.partition(".")[2])
        ways = {one for share, one in hundred.items() if normalise_number(share)
                == normalise_number(printed) or (len(share.partition(".")[2]) > places
                                                 and agree(printed, share))}  # fmt: skip
        found = percentages.proportion(printed)
        assert found in ways if ways else found is None, (printed, ways)


def test_the_proportions_are_looked_up_in_linear_time(assert_linear) -> None:
    def outputs(count: int) -> set[str]:
        draw = random.Random(1)
        return {normalise_number(repr(draw.random())) for _ in range(count)}

    def read(values: set[str]) -> None:
        percentages = Percentages.of(values)
        for n in range(len(values)):
            percentages.proportion(f"{n % 100}")

    assert_linear(outputs, read, 200, "the outputs' proportions, by stored number")
