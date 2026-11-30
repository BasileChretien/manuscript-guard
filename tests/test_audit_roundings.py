"""A number of the paper that the outputs hold at more places (`auditing/roundings.py`, #839):
found, and listed apart from a number printed as stored."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from manuscript_guard.audit import audit, measure_discrimination, normalise_number, render
from manuscript_guard.auditing.abstract import coarser
from manuscript_guard.auditing.report import as_json, items
from manuscript_guard.auditing.roundings import Roundings


def _audited(tmp_path: Path, prose: str, stored: dict[str, object]):
    (tmp_path / "outputs").mkdir(exist_ok=True)
    (tmp_path / "outputs" / "out.json").write_text(json.dumps(stored), encoding="utf-8")
    paper = tmp_path / "paper.md"
    paper.write_text(prose, encoding="utf-8")
    return audit([paper], [tmp_path / "outputs"])


@pytest.mark.parametrize(("printed", "stored", "found"), [
    ("3.8", 3.84, True),
    ("3.85", 3.8512, True),
    ("3.9", 3.84, False),
    # A printed zero is a place the paper gives: 3.84 is not 3.80, and 3.803 is.
    ("3.80", 3.84, False),
    ("3.80", 3.803, True),
    ("1.50", 1.46, False),
    ("52.0", 51.6, False),
    ("52.0", 52.04, True),
    ("10", 9.7, True),
    ("3.840", 3.84, None),
    # It rounds what is stored, and gives no place the outputs do not hold.
    ("1.204", 1.2, False),
    ("-4.1", -4.08, True),
    ("4.1", -4.08, False),
    ("52%", 51.6, True),
    ("1,234.6", 1234.56, True),
    # A number at the edge of its rounding agrees with two, as in the Abstract's comparison.
    ("0.72", 0.725, True),
    ("0.73", 0.725, True),
    ("0.74", 0.725, False),
])  # fmt: skip
def test_a_rounding_keeps_to_the_places_the_paper_prints(
    tmp_path: Path, printed: str, stored: float, found: bool | None
) -> None:
    """`found` is None where the number is in the outputs as it stands."""
    report = _audited(tmp_path, f"The gain was {printed} points.\n", {"gain": stored})
    said = (len(report.matched), len(report.rounded), len(report.unmatched))
    assert said == {True: (0, 1, 0), False: (0, 0, 1), None: (1, 0, 0)}[found]


def test_an_interval_is_a_rounding_where_each_bound_is_in_the_outputs_or_rounds_one(
    tmp_path: Path,
) -> None:
    prose = "The ratio lay in 0.72-0.9, then in 0.72-0.85, then in 0.72-0.91.\n"
    report = _audited(tmp_path, prose, {"low": 0.72, "high": 0.91})
    assert [c.text for c in report.matched] == ["0.72-0.91"]
    assert [c.text for c in report.rounded] == ["0.72-0.9"]
    assert [c.text for c in report.unmatched] == ["0.72-0.85"]


_ENTRY = "Smith J, Doe A. A study of things in people. Journal of Things 2019; 12: 45-52."


def test_a_number_of_a_line_read_as_a_reference_entry_is_never_said_to_be_a_rounding(
    tmp_path: Path,
) -> None:
    """A volume and a page round some number of a large output nearly always, and say nothing
    of the paper: they stay with the numbers not found on such lines."""
    stored = {"a": 11.6, "b": 3.2, "c": 44.9, "d": 51.8, "e": 4.5}
    report = _audited(tmp_path, f"The gain was 4.5 points.\n\n{_ENTRY}", stored)
    assert report.rounded == []
    bare = _audited(tmp_path, f"The gain was 4.5 points.\n\n{_ENTRY}", {"e": 4.5})
    assert bare.reference_like, "the entry is not read as one"
    assert [c.text for c in report.reference_like] == [c.text for c in bare.reference_like]


def test_the_counts_say_each_number_once(tmp_path: Path) -> None:
    """Found as stored and found as a rounding are two counts, neither part of the other."""
    prose = "The gain was 3.4 points in 51.6% of cases, the fall 9.9.\n"
    report = _audited(tmp_path, prose, {"gain": 3.38, "share": 51.6})
    worth = measure_discrimination(report.backing_values)
    shown = render(report, worth)
    assert (
        "1 found in the outputs, 1 found only as a rounding of a number there, 1 not found."
    ) in shown, shown
    assert "of them only as a rounding" not in shown
    assert "1 number found in the outputs, 1 only as a rounding, 1 not found" in shown, shown
    counts = json.loads(as_json(report, worth))["counts"]
    said = (counts["matched"], counts["found_only_as_a_rounding"], counts["not_found"])
    assert said == (1, 1, 1)
    assert counts["numbers"] == 3 + counts["classified"]
    assert len([item for item in items(report) if item.counted]) == 1


def test_what_a_rounding_is_worth_is_measured_beside_what_a_match_is(tmp_path: Path) -> None:
    """Outputs that hold many decimals hold a rounding of nearly every whole number: the
    report says how many, and says to check them, where it lists a rounding."""
    stored = {"gains": [n + 0.37 for n in range(1, 101)]}
    report = _audited(tmp_path, "The gain was 3 points.\n", stored)
    worth = measure_discrimination(report.backing_values)
    assert worth.small_integers == 0.0
    as_rounding = measure_discrimination(report.backing_values, report.roundings)
    assert as_rounding.small_integers == 1.0 and as_rounding.two_decimals < 0.1
    shown = render(report, worth, details=True)
    assert "roundings counted in" in shown, shown
    assert "integers 1-100      100%" in shown and "integers 1-100        0%" in shown, shown
    assert "A match on a small integer means almost nothing here" in shown, shown
    said = json.loads(as_json(report, worth))
    assert said["what_a_match_is_worth"]["integers_1_100"] == 0.0
    assert said["what_a_rounding_is_worth"]["integers_1_100"] == 1.0


def test_nothing_is_said_of_what_a_rounding_is_worth_where_none_is_listed(tmp_path: Path) -> None:
    report = _audited(tmp_path, "The gain was 3.38 points.\n", {"gain": 3.38})
    worth = measure_discrimination(report.backing_values)
    assert "rounding" not in render(report, worth, details=True).split("Abstract against")[0]
    assert "what_a_rounding_is_worth" not in json.loads(as_json(report, worth))


@pytest.mark.parametrize(("prose", "stored"), [
    ("There were 3 patients left.", 3.37),
    ("In all 0 died.", 0.0312),
])  # fmt: skip
def test_a_count_is_found_as_a_rounding_of_a_decimal_near_it(
    tmp_path: Path, prose: str, stored: float
) -> None:
    """A known gap: nothing says which of the outputs' numbers a count is."""
    report = _audited(tmp_path, f"{prose}\n", {"value": stored})
    assert len(report.rounded) == 1 and report.unmatched == []


def test_a_number_printed_to_more_than_ten_places_rounds_nothing(tmp_path: Path) -> None:
    """A known gap: the outputs' numbers are read at ten places, and so is the paper's, so one
    of more is found or not by its first ten, the 4 of "14" too where "12" is stored."""
    prose = "The gain was 0.12345678912, 0.12345678914, 0.1234567891 or 0.123456789.\n"
    report = _audited(tmp_path, prose, {"value": 0.1234567891234567})
    assert [c.text for c in report.matched] == ["0.12345678912", "0.12345678914", "0.1234567891"]
    assert [c.text for c in report.rounded] == ["0.123456789"]
    assert report.unmatched == []


def test_a_stored_number_near_1e_9_is_rounded_where_its_exponent_is_kept(tmp_path: Path) -> None:
    """A known gap: ten places make 9.6e-10 the number 1e-09, whose exponent the normal form
    keeps, 7.3e-10 the text "7e-1", which no number is, and 4e-11 the number 0."""
    for stored, said in ((9.6e-10, "rounded"), (7.3e-10, "unmatched"), (4e-11, "matched")):
        report = _audited(tmp_path, "The P was 0.000.\n", {"p": stored})
        assert len(getattr(report, said)) == 1, stored


def test_a_percentage_is_no_rounding_of_a_proportion(tmp_path: Path) -> None:
    """It is found apart, as a percentage (`tests/test_audit_percentages.py`)."""
    report = _audited(tmp_path, "It was 52% of cases.\n", {"value": 0.516})
    assert report.rounded == [] and [of for _c, of in report.as_percentage] == ["0.516"]


def _by_coarser(printed: str, stored: list[str]) -> bool:
    """The Abstract's relation over every number: `coarser`, at the places printed."""
    _whole, _dot, fraction = printed.partition(".")
    forms = {form for value in stored for form in coarser(value)}
    return (normalise_number(printed), len(fraction)) in forms


@pytest.mark.parametrize("seed", range(40))
def test_a_rounding_is_what_the_abstract_takes_for_one(seed: int) -> None:
    draw = random.Random(seed)
    drawn = [f"{draw.uniform(-12, 12):.{draw.randint(0, 5)}f}" for _ in range(25)]
    stored = sorted({normalise_number(value) for value in drawn})
    roundings = Roundings.of(set(stored))
    for _ in range(200):
        near = float(draw.choice(stored)) + draw.choice((0, 0, 0.05, -0.05, 0.5, -0.5, 0.005))
        printed = f"{near:.{draw.randint(0, 4)}f}"
        if float(printed) == 0:
            printed = printed.lstrip("-")
        assert roundings.holds(printed) == _by_coarser(printed, stored), (printed, stored)


@pytest.mark.parametrize(("prose", "stored"), [
    # Their normal forms lose the exponent's zero: "7e-1", "1.2345e+2" (round 1 of #842).
    ("In all 1 died.", 7.3e-10),
    ("The gain was 123.5 points.", 1.2345e20),
    ("The gain was 123.5 points.", 1.2345e200),
])  # fmt: skip
def test_a_number_stored_with_a_long_exponent_is_rounded_by_none(
    tmp_path: Path, prose: str, stored: object
) -> None:
    report = _audited(tmp_path, f"{prose}\n", {"value": stored})
    assert report.rounded == [] and len(report.unmatched) == 1


def test_a_small_number_stored_with_an_exponent_is_rounded_as_any_other(tmp_path: Path) -> None:
    report = _audited(tmp_path, "The P was 0.0000, then 0.00003.\n", {"p": 0.0000312})
    assert [c.text.rstrip(".") for c in report.rounded] == ["0.0000", "0.00003"]


@pytest.mark.parametrize("dash", ["-", "\N{MINUS SIGN}", "\N{EN DASH}"])
@pytest.mark.parametrize("digits", [".52", "0.52"])
def test_a_rounding_s_sign_is_read_however_it_is_typed(dash: str, digits: str) -> None:
    """The normal form reads each as a minus, before a bare point too (round 1 of #842)."""
    assert Roundings.of({"-0.523"}).holds(f"{dash}{digits}")
    assert not Roundings.of({"0.523"}).holds(f"{dash}{digits}")


def test_a_check_that_found_roundings_stands_to_be_looked_at(tmp_path: Path) -> None:
    """As the Abstract's do: the PDF's tile said "nothing found" over them."""
    from manuscript_guard.auditing.report import MEMBERSHIP
    from manuscript_guard.auditing.summary import CLEAR, LOOK, standings

    report = _audited(tmp_path, "The gain was 3.4 points.\n", {"gain": 3.38})
    assert standings(report)[MEMBERSHIP] == LOOK
    stored = _audited(tmp_path, "The gain was 3.38 points.\n", {"gain": 3.38})
    assert standings(stored)[MEMBERSHIP] == CLEAR


def test_a_referee_draft_counts_a_rounding_among_what_the_check_reported(tmp_path: Path) -> None:
    from manuscript_guard.auditing.draft import _checks_of_audit

    report = _audited(tmp_path, "The gain was 3.4 points.\n", {"gain": 3.38})
    said = [row for row in _checks_of_audit(report, items(report)) if "outputs" in row[0]]
    assert said == [("Numbers against the outputs", "1 number looked for among 1 output", 1)]


def test_a_stale_number_that_rounds_another_is_found(tmp_path: Path) -> None:
    """A known gap: nothing says which of the outputs' numbers a number is."""
    report = _audited(tmp_path, "The gain was 3.9 points.\n", {"gain": 3.84, "other": 3.92})
    assert [c.text for c in report.rounded] == ["3.9"]


@pytest.mark.parametrize("printed", [
    "1e-999999999", "1e999999999", "0." + "1" * 5000, "9" * 5000, "NaN", "Infinity", "-", "abc",
], ids=lambda printed: printed[:12])  # fmt: skip
def test_a_number_of_absurd_size_is_a_rounding_of_nothing(printed: str) -> None:
    assert Roundings.of({"3.84", "51.6", "7"}).holds(printed) is False
    assert Roundings.of(set()).holds(printed) is False


@pytest.mark.parametrize("stored", [
    "1.2345678901234567890e-3000000", "1.2345678901234567890E-30", "7e-1", "1.2345e+2", "abc",
    "1e999999999", "nan", "0." + "1" * 3_000_000,
], ids=lambda stored: stored[:12])  # fmt: skip
def test_a_stored_text_that_is_no_plain_number_is_rounded_by_none(stored: str) -> None:
    """`7e-1` is what the normal form makes of 7.3e-10, and a text too long for it keeps any
    exponent, one past what the arithmetic takes among them."""
    for printed in ("0", "0.7", "1", "123", "123.5"):
        assert Roundings.of({stored}).holds(printed) is False


@pytest.mark.parametrize("stored", ["7", "100", "-2500", "12e5", "1,5", "20-30", "10/40"])
def test_no_number_without_a_decimal_point_is_kept_to_be_rounded(stored: str) -> None:
    assert Roundings.of({stored}) == Roundings()


def _at_full_precision(count: int) -> list[str]:
    """As many numbers drawn at 16 digits, at the ten places the normal form keeps, over a
    range that grows with them: a printed number has as many of them near it at any size."""
    draw = random.Random(1)
    return [normalise_number(repr(draw.random() * count / 200)) for _ in range(count)]


def test_each_stored_number_is_kept_once() -> None:
    """Not in each form it rounds to, some ten of them, which took ten seconds for 20,000
    numbers drawn at 16 digits: linear in them, so no ratio of two sizes sees it."""
    stored = _at_full_precision(500)
    assert len(set(stored)) == 500
    kept = Roundings.of(stored)
    assert sorted(kept.printed) == sorted(stored)
    assert len(kept.values) == len(kept.places) == 500


def test_the_outputs_are_looked_up_in_linear_time(assert_linear) -> None:
    """A look through every stored number for each printed one would be quadratic."""

    def read(stored: list[str]) -> None:
        roundings = Roundings.of(stored)
        for n in range(len(stored)):
            roundings.holds(f"{n / 200:.2f}")

    assert_linear(_at_full_precision, read, 200, "the outputs' roundings, by stored number")
