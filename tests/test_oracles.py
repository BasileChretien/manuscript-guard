"""G8's P rule, and GRIM, GRIMMER and DEBIT, held to the programs the field checks them with.

The suite holds what Word does to Word over COM, and what Quarto does to `quarto inspect`.
Here it holds two rules to outside programs that do the same arithmetic:

* statcheck (Nuijten and Epskamp, github.com/MicheleNuijten/statcheck, GPL-3) reads a test
  statistic and its P as APA style prints them, works out the P from the statistic, and says
  whether the printed P disagrees with it and whether the disagreement crosses 0.05. G8 does
  the same (`stats/reported.py`, `stats/special.py`; `p-inconsistent`, `p-decision-error`).
* scrutiny (Jung, github.com/lhdjung/scrutiny, MIT) runs GRIM, GRIMMER and DEBIT, which
  `stats/granularity.py` writes from their papers and from rsprite2.

Both run as programs, through `Rscript` and `tests/data/oracles.R`, once a batch and with a
time limit. Nothing of either is imported, so statcheck's licence touches nothing of the
package. The tests skip where R or either package is missing, or scrutiny is older than
1.0.0, whose NEWS lists the GRIMMER and DEBIT results of 0.6.1 that it put right.

What is compared. Of each sentence: the tests each reads, the sentences being drawn in forms
both read (statcheck reads no Markdown, no "df =", no thousands' comma, no "P" in capitals);
the P of the statistic and degrees of freedom as printed; whether the printed P disagrees
with the statistic, `p-inconsistent` against statcheck's `error`; and whether that crosses
0.05, `p-decision-error` against `decision_error`. Of each mean, GRIM's, GRIMMER's and
DEBIT's verdict; where the package cannot tell (None: an n too large for GRIM), scrutiny's
TRUE or NA agrees with it.

A disagreement fails unless a cause of `CAUSES` explains it and
`tests/data/oracle_expected.yaml` lists that cause, with its reason. A cause is worked out
from the input at hand, never from the kind it was drawn as. A P printed as nought, say,
explains statcheck's error only where statcheck, given the same P written as less than half
a unit of its last place, says what the package says.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from itertools import combinations_with_replacement, product
from pathlib import Path
from typing import Any

import pytest
import yaml
from generated import generated, oracle_means, oracle_sentences
from hypothesis import given
from test_r_emitter import RSCRIPT

from manuscript_guard.stats import granularity, reported, special
from manuscript_guard.text.masking import mask

DATA = Path(__file__).resolve().parent / "data"
ORACLES = DATA / "oracles.R"
EXPECTED = DATA / "oracle_expected.yaml"
#: How long one batch may take, in seconds. R and both packages load in a few, and a batch
#: is read in a few more.
LIMIT = 300
#: How many batches each comparison draws. Each is one run of R.
BATCHES = 3
#: The tools a listed divergence is of.
TOOLS = ("statcheck", "scrutiny")

#: On a test that runs R. The others read the list of divergences, or try samples.
needs_r = pytest.mark.skipif(RSCRIPT is None, reason="R is not installed")


def asked(batch: dict[str, list]) -> dict[str, Any]:
    """What statcheck and scrutiny say of `batch`, from one run of `oracles.R`. Skips where R
    lacks a package the batch needs."""
    with tempfile.TemporaryDirectory() as folder:
        given_file, said = Path(folder) / "batch.json", Path(folder) / "answers.json"
        given_file.write_text(json.dumps(batch, ensure_ascii=False), encoding="utf-8")
        run = subprocess.run(
            [RSCRIPT, "--vanilla", str(ORACLES), str(given_file), str(said)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=LIMIT, check=False,
        )  # fmt: skip
        if run.returncode == 3:
            pytest.skip(f"R lacks what the oracles need: {run.stdout.strip()}")
        assert run.returncode == 0, f"{run.stdout}\n{run.stderr}"
        return json.loads(said.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Differs:
    """One disagreement: on what, the package's answer and the oracle's, the input, and the
    listed cause that explains it, None where none does."""

    on: str
    ours: Any
    theirs: Any
    given: str
    cause: str | None = None

    def __str__(self) -> str:
        return (f"{self.on}: the package says {self.ours!r}, the oracle {self.theirs!r}: "
                f"{self.given}")


def listed() -> dict[str, dict[str, dict[str, Any]]]:
    """The divergences `oracle_expected.yaml` lists, by tool and by cause."""
    loaded = yaml.safe_load(EXPECTED.read_text(encoding="utf-8")) or {}
    return {tool: {entry["cause"]: entry for entry in loaded.get(tool) or []} for tool in TOOLS}


# ------------------------------------------------------------------------------ statcheck


@dataclass(frozen=True)
class Read:
    """A test as G8 reads and judges it, with what statcheck says of it and of its twin."""

    test: reported.Reported
    verdict: reported.Verdict
    #: The P of the statistic and the degrees of freedom as printed.
    point: float
    theirs: dict[str, Any]
    twin: dict[str, Any] | None


def _df(test: reported.Reported) -> tuple[float, ...]:
    return tuple(float(reported._pointed(d)) for d in test.df)


def _point(test: reported.Reported) -> float:
    return reported._p(test.kind, abs(float(reported._number(test.statistic))), _df(test))


def twin(sentence: str, test: reported.Reported) -> str | None:
    """`sentence` with its P written as statcheck rounds it as G8 does: a P printed as nought
    as less than half a unit of its last place, ".000" as "< 0.0005", and one with a power of
    ten in plain decimals. None for any other P."""
    if test.sign != "=":
        return None
    value = Decimal(reported._pointed(test.p))
    if value == 0:
        written = f"< {Decimal(5).scaleb(-len(test.p.partition('.')[2]) - 1):f}"
    elif "e" in test.p.lower():
        written = f"= {value:f}"
    else:
        return None
    return re.sub(rf"p\s*=\s*{re.escape(test.p)}", f"p {written}", sentence, count=1)


def _nought(read: Read) -> bool:
    return (Decimal(reported._pointed(read.test.p)) == 0 and read.twin is not None
            and read.twin["error"] is read.verdict.inconsistent)  # fmt: skip


def _power_of_ten(read: Read) -> bool:
    return ("e" in read.test.p.lower() and read.twin is not None
            and read.twin["error"] is read.verdict.inconsistent)  # fmt: skip


def _at_alpha(read: Read) -> bool:
    return (read.test.sign == "=" and Decimal(reported._pointed(read.test.p)) == Decimal("0.05")
            and read.verdict.inconsistent)  # fmt: skip


def _straddling(read: Read) -> bool:
    return read.verdict.inconsistent and read.verdict.low < reported.ALPHA <= read.verdict.high


def _decimal_df(read: Read) -> bool:
    """Some degrees of freedom are printed with a decimal; the P the statistic gives at them
    as printed misses the printed P, and some value they and the statistic allow, half a unit
    of the last place either side, gives a P that meets it. Worked out here, not by G8."""
    if not any("." in d for d in read.test.df):
        return False
    printed = reported.p_range(read.test.sign, read.test.p)
    if printed is None:
        return False
    low, high = _half(str(abs(reported._number(read.test.statistic))))
    statistic = (float(max(low, Fraction(0))), float(high))
    dfs = [tuple(map(float, _half(d))) if "." in d else (float(d), float(d))
           for d in map(reported._pointed, read.test.df)]  # fmt: skip

    def misses(ps: list[float]) -> bool:
        return max(ps) < printed[0] or min(ps) > printed[1]

    at_printed = [reported._p(read.test.kind, s, _df(read.test)) for s in statistic]
    allowed = [reported._p(read.test.kind, s, df) for s in statistic for df in product(*dfs)]
    return misses(at_printed) and not misses(allowed)


@dataclass(frozen=True)
class Cause:
    """Why the package and an oracle may disagree: on what, what each says, and whether the
    input at hand is one this explains."""

    on: str
    ours: Any
    theirs: Any
    holds: Callable[[Any], bool]


def _differs_on(read: Read, sentence: str) -> list[Differs]:
    theirs = read.theirs
    found = []
    if not math.isclose(read.point, theirs["computed_p"], rel_tol=1e-6, abs_tol=1e-300):
        found.append(Differs("computed p", read.point, theirs["computed_p"], sentence))
    if read.verdict.inconsistent is not theirs["error"]:
        found.append(Differs("inconsistent", read.verdict.inconsistent, theirs["error"], sentence))
    if read.verdict.decision is not theirs["decision_error"]:
        found.append(
            Differs("decision", read.verdict.decision, theirs["decision_error"], sentence)
        )
    return found


def compare_statcheck(sentences: list[str]) -> list[Differs]:
    """Every disagreement between G8 and statcheck on `sentences`, each with the listed cause
    that explains it, where one does."""
    ours = [reported.reported_tests(mask(sentence)) for sentence in sentences]
    twins = {at: made for at, (sentence, tests) in enumerate(zip(sentences, ours, strict=True))
             if len(tests) == 1 and (made := twin(sentence, tests[0])) is not None}  # fmt: skip
    answers = asked({"sentences": [*sentences, *twins.values()], "grim": [], "grimmer": [],
                     "debit": []})  # fmt: skip
    of_twin = dict(zip(twins, answers["statcheck"][len(sentences) :], strict=True))
    causes = {name: CAUSES[name] for name in listed()["statcheck"]}
    found: list[Differs] = []
    for at, (sentence, tests) in enumerate(zip(sentences, ours, strict=True)):
        theirs = answers["statcheck"][at]
        if isinstance(theirs, dict):
            found.append(Differs("raised", None, theirs.get("raised"), sentence))
            continue
        if len(tests) != len(theirs):
            found.append(Differs("read", len(tests), len(theirs), sentence))
            continue
        twin_said = of_twin.get(at)
        for test, said in zip(tests, theirs, strict=True):
            verdict = reported.judge(test)
            if verdict is None:
                found.append(Differs("judged", None, said["error"], sentence))
                continue
            read = Read(test, verdict, _point(test), said,
                        twin_said[0] if isinstance(twin_said, list) and twin_said else None)
            for one in _differs_on(read, sentence):
                cause = next((name for name, why in causes.items()
                              if (why.on, why.ours, why.theirs) == (one.on, one.ours, one.theirs)
                              and why.holds(read)), None)  # fmt: skip
                found.append(Differs(one.on, one.ours, one.theirs, one.given, cause))
    return found


# ------------------------------------------------------------------------------- scrutiny


def _places(printed: str) -> int:
    return len(printed.partition(".")[2])


def _half(printed: str) -> tuple[Fraction, Fraction]:
    value, half = Fraction(Decimal(printed)), Fraction(1, 2 * 10 ** _places(printed))
    return value - half, value + half


def attainable(x: str, sd: str, n: int, items: int) -> bool:
    """Whether some `n` whole numbers, each a person's sum of `items` answers, have a mean
    over `n` times `items` within half a unit of `x` and a sample SD of the persons' means
    within half a unit of `sd`: tried sample by sample, which is quick for a few people."""
    count = n * items
    lowest, highest = _half(x)
    low, high = _half(sd)
    low = max(low, Fraction(0))
    # No number is further from the mean than its SD times the square root of n - 1.
    reach = math.ceil(high * items * n) + 1
    for total in range(math.ceil(lowest * count), math.floor(highest * count) + 1):
        middle = total // n
        for sample in combinations_with_replacement(range(middle - reach, middle + reach + 1),
                                                    n - 1):  # fmt: skip
            last = total - sum(sample)
            if last < sample[-1]:
                continue
            numbers = (*sample, last)
            variance = Fraction(n * sum(v * v for v in numbers) - total * total,
                                n * (n - 1) * items * items)  # fmt: skip
            if low**2 <= variance <= high**2:
                return True
    return False


def _ours(test: str, one: dict[str, Any]) -> bool | None:
    if test == "grim":
        return granularity.possible(one["x"], one["n"], one["items"])
    if test == "grimmer":
        return granularity.sd_possible(one["x"], one["sd"], one["n"], one["items"])
    return granularity.binary_possible(one["x"], one["sd"], one["n"])


def _agrees(ours: bool | None, theirs: Any) -> bool:
    """The same verdict; or the package cannot tell and scrutiny passes or cannot tell."""
    return ours is theirs or (ours is None and theirs in (True, None))


def compare_scrutiny(drawn: dict[str, list[dict[str, Any]]]) -> list[Differs]:
    """Every disagreement between the package's GRIM, GRIMMER and DEBIT and scrutiny's on
    `drawn`, each with the listed cause that explains it, where one does."""
    tests = ("grim", "grimmer", "debit")
    answers = asked({"sentences": [], **{test: drawn.get(test, []) for test in tests}})
    causes = {name: CAUSES[name] for name in listed()["scrutiny"]}
    found: list[Differs] = []
    for test in tests:
        for one, theirs in zip(drawn.get(test, []), answers[test], strict=True):
            ours = _ours(test, one)
            if _agrees(ours, theirs):
                continue
            given_as = json.dumps(one, ensure_ascii=False)
            cause = next((name for name, why in causes.items()
                          if (why.on, why.ours, why.theirs) == (test, ours, theirs)
                          and why.holds(one)), None)  # fmt: skip
            found.append(Differs(test, ours, theirs, given_as, cause))
    return found


# ---------------------------------------------------------------------------- the causes

#: Every cause a disagreement may have, by the name `oracle_expected.yaml` lists it under.
CAUSES: dict[str, Cause] = {
    "a P printed as nought": Cause("inconsistent", False, True, _nought),
    "a P printed with a power of ten": Cause("inconsistent", False, True, _power_of_ten),
    "a P printed as 0.05": Cause("decision", False, True, _at_alpha),
    "a statistic whose P may be either side of 0.05": Cause("decision", False, True,
                                                            _straddling),
    "degrees of freedom printed with a decimal": Cause("inconsistent", False, True,
                                                       _decimal_df),
}  # fmt: skip


def _unexplained(found: list[Differs]) -> str:
    return "\n".join(str(one) for one in found if one.cause is None)


# ------------------------------------------------------------------------ the comparisons


@needs_r
@generated(BATCHES, cut_down=False)
@given(oracle_sentences())
def test_a_p_is_worked_out_from_its_statistic_as_statcheck_works_it_out(
    drawn: list[tuple[str, str]],
) -> None:
    """Every kind of P beside every kind of test, each sentence read by G8 and by statcheck:
    they read the same tests, work out the same P from each, and say the same of whether the
    printed P disagrees with it and whether the disagreement crosses 0.05, but where a listed
    cause explains the difference."""
    found = compare_statcheck([sentence for _kind, sentence in drawn])
    assert not _unexplained(found), _unexplained(found)


@needs_r
@generated(BATCHES, cut_down=False)
@given(oracle_means())
def test_grim_grimmer_and_debit_say_what_scrutiny_says(
    drawn: dict[str, list[dict[str, Any]]],
) -> None:
    """Every kind of mean, mean with its SD, and proportion with its SD, each held by the
    package and by scrutiny: GRIM, GRIMMER and DEBIT give the same verdicts, but where a
    listed cause explains the difference."""
    found = compare_scrutiny(drawn)
    assert not _unexplained(found), _unexplained(found)


def test_each_divergence_listed_is_named_and_reasoned() -> None:
    """Each entry of `oracle_expected.yaml` names a cause the comparisons know, under the
    tool whose disagreement it explains, and says why; and each cause is listed once."""
    loaded = yaml.safe_load(EXPECTED.read_text(encoding="utf-8"))
    assert set(loaded) == set(TOOLS), set(loaded)
    names = []
    for tool in TOOLS:
        for entry in loaded[tool] or []:
            assert set(entry) == {"cause", "example", "why"}, entry
            assert entry["cause"] in CAUSES, entry["cause"]
            on = CAUSES[entry["cause"]].on
            assert (tool == "scrutiny") is (on in ("grim", "grimmer", "debit")), entry["cause"]
            assert len(" ".join(entry["why"].split())) > 80, entry["cause"]
            names.append(entry["cause"])
    assert sorted(names) == sorted(CAUSES), sorted(set(CAUSES) ^ set(names))


@needs_r
def test_each_divergence_listed_is_one_its_example_shows() -> None:
    """Each listed divergence's example, put to the package and to the oracle, disagrees as
    the cause says, explained by that cause, and in nothing else: an entry no example shows,
    or whose example is explained by another, is no divergence the list should keep."""
    entries = listed()
    statcheck = list(entries["statcheck"].values())
    scrutiny = list(entries["scrutiny"].values())
    seen: dict[str, list[Differs]] = {}
    if statcheck:
        found = compare_statcheck([entry["example"] for entry in statcheck])
        for entry in statcheck:
            seen[entry["cause"]] = [one for one in found if one.given == entry["example"]]
    if scrutiny:
        for entry in scrutiny:
            example = dict(entry["example"])
            test = example.pop("test")
            seen[entry["cause"]] = compare_scrutiny({test: [example]})
    for cause, found in seen.items():
        assert found and all(one.cause == cause for one in found), (cause, [*map(str, found)])


# --------------------------------------------------------------------- a rule broken


def _t_is_one_sided(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(reported, "p_t", lambda t, df: special.p_t(t, df) / 2)


def _a_statistic_is_its_printed_value(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(reported, "_range", lambda printed: (float(printed), float(printed)))


def _chi_squared_from_its_lower_tail(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(reported, "p_chi2", lambda chi2, df: 1.0 - special.p_chi2(chi2, df))


def _decimal_degrees_of_freedom_never_disagree(patch: pytest.MonkeyPatch) -> None:
    judge = reported.judge

    def judged(test: reported.Reported, alpha: float = reported.ALPHA) -> Any:
        verdict = judge(test, alpha)
        if verdict is None or not any("." in d for d in test.df):
            return verdict
        return replace(verdict, inconsistent=False, decision=False)

    patch.setattr(reported, "judge", judged)


def _a_total_at_the_upper_tie_is_left_out(patch: pytest.MonkeyPatch) -> None:
    def span(printed: Fraction, places: int, count: int) -> tuple[int, int]:
        half = Fraction(1, 2 * 10**places)
        return math.ceil((printed - half) * count), math.ceil((printed + half) * count) - 1

    patch.setattr(granularity, "_span", span)


def _the_items_are_forgotten(patch: pytest.MonkeyPatch) -> None:
    possible = granularity.possible
    patch.setattr(granularity, "possible", lambda mean, n, items=1: possible(mean, n))


def _any_sd_goes_with_a_possible_mean(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(granularity, "_square_sums", lambda total, bounds: (0, 0))


def _few_numbers_are_held_to_their_sums_of_squares(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(granularity, "_FEW", 2)


def _binary_data_have_the_population_sd(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(granularity, "_binary_variance",
                  lambda ones, n: Fraction(ones * (n - ones), n * n))  # fmt: skip


_P = test_a_p_is_worked_out_from_its_statistic_as_statcheck_works_it_out
_MEANS = test_grim_grimmer_and_debit_say_what_scrutiny_says
#: A rule broken in place, and the comparison that has to fail on it.
BROKEN_RULES = {
    "a t's P is one-sided": (_t_is_one_sided, _P),
    "a statistic is its printed value": (_a_statistic_is_its_printed_value, _P),
    "chi-squared from its lower tail": (_chi_squared_from_its_lower_tail, _P),
    "decimal degrees of freedom never disagree": (_decimal_degrees_of_freedom_never_disagree,
                                                  _P),  # fmt: skip
    "a total at the upper tie is left out": (_a_total_at_the_upper_tie_is_left_out, _MEANS),
    "the items are forgotten": (_the_items_are_forgotten, _MEANS),
    "any SD goes with a possible mean": (_any_sd_goes_with_a_possible_mean, _MEANS),
    "few numbers are held to their sums of squares": (
        _few_numbers_are_held_to_their_sums_of_squares, _MEANS),
    "binary data have the population SD": (_binary_data_have_the_population_sd, _MEANS),
}


@needs_r
@pytest.mark.parametrize("case", sorted(BROKEN_RULES))
def test_a_comparison_fails_when_the_rule_it_holds_is_broken(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A comparison that passes on a broken rule holds nothing, and what it draws decides
    whether it does: a tie never drawn would let GRIM round one way. Each case breaks one
    rule in place and runs the comparison there for it, which has to fail on an assertion."""
    break_it, held = BROKEN_RULES[case]
    break_it(monkeypatch)
    try:
        held()
    except AssertionError:
        return
    except Exception as raised:
        failed = getattr(raised, "exceptions", ())
        assert failed and all(isinstance(one, AssertionError) for one in failed), raised
        return
    pytest.fail(f"with {case}, the comparison still holds", pytrace=False)


def test_a_sample_is_tried_whole_number_by_whole_number() -> None:
    """`attainable`, which tries every sample one by one, finds the samples that have an SD
    and none that do not, and the package's GRIMMER, which tries them its own way, says the
    same: 1, 5 and 7 have a mean of 4.33 and an SD of 3.06; no three whole numbers have a
    mean of 4.3 and an SD of 2.7, nor two a mean of 1.0 and an SD of 2.0, which only two
    numbers the square root of 2 either side of 1 have. And each three numbers from 1 to 3
    have the mean and the SD they print."""
    cases = [("4.33", "3.06", 3, 1, True), ("4.3", "2.7", 3, 1, False),
             ("1.0", "2.0", 2, 1, False), ("2.17", "0.29", 3, 2, True)]  # fmt: skip
    cases += [(str((Decimal(a + b + c) / 3).quantize(Decimal("0.01"))), _sd_of((a, b, c)), 3,
               1, True) for a, b, c in product(range(1, 4), repeat=3)]  # fmt: skip
    for x, sd, n, items, verdict in cases:
        assert attainable(x, sd, n, items) is verdict, (x, sd, n, items)
        assert granularity.sd_possible(x, sd, n, items) is verdict, (x, sd, n, items)


@generated(BATCHES, cut_down=False)
@given(oracle_means())
def test_grimmer_of_two_to_four_numbers_is_what_trying_each_sample_says(
    drawn: dict[str, list[dict[str, Any]]],
) -> None:
    """Without R: each SD drawn for two to four numbers, beside a mean GRIM leaves possible,
    the package's GRIMMER passes where some sample tried one by one has it, and only there.
    Those draws hold an SD of real answers a few units off and one that only a sum of
    squares of the total's parity allows."""
    few = [one for one in drawn["grimmer"] if 2 <= one["n"] < 5
           and granularity.possible(one["x"], one["n"], one["items"])]  # fmt: skip
    assert any(one["kind"] == "unreached" for one in few), few
    for one in few:
        assert granularity.sd_possible(one["x"], one["sd"], one["n"], one["items"]) is (
            attainable(one["x"], one["sd"], one["n"], one["items"])), one


def _sd_of(numbers: tuple[int, ...]) -> str:
    n, total = len(numbers), sum(numbers)
    variance = Fraction(n * sum(v * v for v in numbers) - total * total, n * (n - 1))
    return f"{math.sqrt(variance):.2f}"
