"""What the gates on the results say, and on the software and the methods that made them, keeps
its pattern and its values (`said`): the English is the one printed before, and a front end can
make it again from `--json` alone."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from said_again import again, sentence, told

from manuscript_guard.contracts.results import Results, Table
from manuscript_guard.contracts.values import Value
from manuscript_guard.gates import analyses_named, baseline, bound_comparisons, bound_units
from manuscript_guard.gates.consistency import check_consistency
from manuscript_guard.gates.recomputed import Adjusted, _p_finding
from manuscript_guard.gates.relations import check_relations
from manuscript_guard.gates.reported import Stated, _claim_message
from manuscript_guard.gates.software import judge_software
from manuscript_guard.gates.software_methods import judge_named
from manuscript_guard.said import say
from manuscript_guard.stats.reported import judge, reported_tests


def _value(key: str, value: object, display: str | None = None, **more: Any) -> Value:
    return Value(key, value, str(value) if display is None else display, "computed", **more)


def _results(*values: Value, **more: Any) -> Results:
    return Results({value.key: value for value in values}, (), **more)


def _related(kind: str, of: list[str], *values: Value) -> dict[str, Any]:
    relation = {"kind": kind, "key": "a", "of": of, "source": None}
    (finding,) = check_relations(_results(*values, relations=(relation,))).findings
    return told(finding.message)


def test_a_relation_says_its_word_as_words_and_an_order_by_its_name() -> None:
    of_nothing = _related("ratio", ["b", "c"], _value("a", 2), _value("b", 4), _value("c", 0))
    assert again(of_nothing) == (
        "a is 2, and the ratio of b, c is undefined, the denominator being 0")  # fmt: skip
    assert of_nothing["values"]["kind"] == sentence("ratio")
    assert of_nothing["values"]["of"] == ["b", "c"]
    assert of_nothing["values"]["said"] == sentence("undefined, the denominator being 0")
    counted = _related("sum", ["b", "c"], _value("a", 6), _value("b", 2), _value("c", 3))
    assert counted["values"]["said"] == "5"
    # What the analysis writes, no word of the sentence's.
    unlike = _related("in_order", ["b"], _value("a", 2), _value("b", "2024-01-02"))
    assert again(unlike) == "in_order of a and b: 2 and 2024-01-02 are not both dates or numbers"
    assert unlike["values"]["kind"] == "in_order"
    after = _related("in_order", ["b"], _value("a", "2025-01-02"), _value("b", "2024-01-02"))
    more = _related("at_most", ["b"], _value("a", 5), _value("b", 2))
    assert after["pattern"] == "{key} ({display}) is after {other} ({other_display})"
    assert more["pattern"] == "{key} ({display}) is more than {other} ({other_display})"


def test_a_relation_with_too_few_keys_says_what_it_takes_in_a_sentence_of_its_own() -> None:
    few = _related("ratio", ["b"], _value("a", 2), _value("b", 4))
    assert again(few) == "a ratio of a names 1 key(s); a ratio is of 2"
    assert few["values"]["takes"] == {
        "pattern": "a {kind} is of {count}", "values": {"kind": sentence("ratio"), "count": 2},
    }  # fmt: skip
    unknown = _related("product", ["b"], _value("a", 2), _value("b", 4))
    assert unknown["values"]["kind"] == "product"
    assert unknown["values"]["takes"]["values"]["kinds"][0] == "sum"


@pytest.mark.parametrize(("number", "display", "end"), [
    (0, "0", "0, written whole: a, b"), (0, "0.00", "0, written with decimals: a, b"),
    (0.47, "0.47", "0.47: a, b"),
])  # fmt: skip
def test_the_way_a_shared_value_is_written_has_a_pattern_for_each(
    number: float, display: str, end: str
) -> None:
    (finding,) = check_consistency(
        _results(_value("b", number, display), _value("a", number, display))).findings  # fmt: skip
    assert finding.message == f"2 quoted keys hold the value {end}"
    made = told(finding.message)
    assert made["values"] == {"count": 2, "value": f"{number:.12g}", "keys": ["a", "b"]}


def test_a_family_is_quoted_in_the_message_and_as_typed_in_the_hint() -> None:
    (finding,) = check_consistency(_results(
        *(_value(key, number, family="it's", of="e") for key, number in (("a", 0.1), ("b", 0.2)))
    )).findings  # fmt: skip
    assert told(finding.message)["values"]["family"] == repr("it's")
    assert told(finding.hint)["values"] == {"family": "it's"}


def test_the_p_columns_of_a_baseline_table_are_joined_by_a_word_each() -> None:
    table = Table(
        key="t1",
        columns=("Age", "P", "p value", "P value"),
        rows=(),
        caption="Baseline characteristics",
        align=(),
        quoted=True,
        source=None,
    )
    (design, *_) = sorted(baseline.consort_designs())
    (finding,) = baseline.judge_baseline(Path("none"), design, {"t1": table}).findings
    made = told(finding.message)
    assert "(" + " and ".join(map(repr, baseline.p_columns(table.columns))) + ")" in finding.message
    assert made["values"]["what"] == {"pattern": "table {key}", "values": {"key": "'t1'"}}
    assert made["values"]["says"] == sentence(str(baseline.SAYS))
    # The hint of an emitted table is the other's, after what is done to the table.
    assert finding.hint == "emit the table without the P column: " + baseline.HINT


@pytest.mark.parametrize(("before", "threshold"), [("P values", False), ("P", True)])
def test_a_contradicted_comparison_says_the_display_it_would_take(
    before: str, threshold: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = f"{before} < {{{{results.k}}}}."
    bound = SimpleNamespace(path=Path("m.md"), view=text, text=text, latex=False)
    monkeypatch.setattr(bound_comparisons, "bound_files", lambda project: [bound])
    report = bound_comparisons.check_bound_comparisons(None, _results(_value("k", 0.0512, "0.05")))
    (finding,) = report.findings
    assert finding.message == (
        "results.k prints '0.05' beside '<', which says the value is below 0.05, or at it, but "
        "the value is 0.0512")  # fmt: skip
    told(finding.message)
    assert told(finding.hint)["values"] == {"display": "<0.05"}
    assert finding.hint.endswith("then nothing is wrong") is threshold


def test_a_unit_that_differs_is_told_from_the_one_emitted(monkeypatch) -> None:
    text = "The dose was {{results.k}} mg."
    bound = SimpleNamespace(path=Path("m.md"), view=text, text=text, latex=False)
    monkeypatch.setattr(bound_units, "bound_files", lambda project: [bound])
    (finding,) = bound_units.check_bound_units(None, _results(_value("k", 5, unit="kg"))).findings
    assert told(finding.message)["values"] == {"key": "k", "written": "'mg'", "emitted": "'kg'"}


@pytest.mark.parametrize(("times", "here"), [
    (1, "'the test' here"), (2, "'the test' here, and 1 more time after"),
    (4, "'the test' here, and 3 more times after"),
])  # fmt: skip
def test_a_method_named_again_has_a_pattern_for_once_twice_and_more(
    times: int, here: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    method = analyses_named.methods()[0]
    found = [analyses_named.Named(method.id, Path("m.md"), 3, at, "the test",
                                  analyses_named.RESULTS) for at in range(times)]  # fmt: skip
    monkeypatch.setattr(analyses_named, "named", lambda project: (found, True, True))
    (finding,) = analyses_named.check_analyses_named(None).findings
    assert finding.message == (
        f"the Results name {method.name} ({here}), and the Methods never do")  # fmt: skip
    assert told(finding.message)["values"].get("count") == (times - 1 if times > 2 else None)


PLAN = "# Plan\n\n## Software\n\n- `survival` 3.5, for the model.\n"


@pytest.mark.parametrize(("plan", "end"), [
    ("# Plan\n", "and the plan has no Software section"),
    (PLAN, "and the plan's Software section does not name it"),
    (PLAN + "\n### Considered and not used\n\n- `lme4`, for the same.\n",
     "and the plan's Software section lists it among those considered and not used"),
])  # fmt: skip
def test_a_package_no_item_names_says_why_in_the_sentence_itself(plan: str, end: str) -> None:
    read = {"analysis/a.R": "library(survival)\nlibrary(lme4)\n"}
    findings = judge_software(Path("."), plan, read, (), frozenset(), "analysis").findings
    (finding,) = [one for one in findings if one.message.startswith("analysis/a.R loads lme4")]
    assert finding.message == f"analysis/a.R loads lme4, {end}"
    assert told(finding.message)["values"] == {"script": "analysis/a.R", "package": "lme4"}
    assert told(finding.hint)["values"] == {"package": "lme4"}


@pytest.mark.parametrize(("script", "cite"), [
    ({"analysis/a.R": "library(survival)\n"},
     {"pattern": "the reference its authors ask for, which `citation(\"{package}\")` prints in R",
      "values": {"package": "survival"}}),
    ({"analysis/a.py": "import survival\n"},
     sentence("the reference its authors ask for, which its documentation gives")),
])  # fmt: skip
def test_what_to_cite_for_a_package_is_a_sentence_in_the_hint(script: dict, cite: dict) -> None:
    for methods in ("We fitted a model.", "We used survival."):
        report = judge_named(Path("."), PLAN, script, (), frozenset(), methods, [])
        (finding,) = report.findings
        told(finding.message)
        assert told(finding.hint)["values"]["citing"] == cite


@pytest.mark.parametrize(("keys", "places", "text"), [
    (["a"], 1, "than the Results sentence that binds results.a (r0.md:1): says more"),
    (["a", "b"], 1, "that binds results.a and results.b (r0.md:1): says more"),
    (["a", "b", "c"], 3, "than each of the 3 Results sentences that bind results.a, results.b "
     "and results.c (r0.md:1, r1.md:2 and r2.md:3); against the first, says more"),
])  # fmt: skip
def test_the_keys_and_the_places_of_a_claim_are_listed_with_a_last_one(
    keys: list[str], places: int, text: str
) -> None:
    held = [(Path(f"manuscript/r{at}.md"), Stated("a", "x", at + 1)) for at in range(places)]
    moved = SimpleNamespace(message=say("{lead}: {moved}", lead="it moved", moved="says more"))
    said = _claim_message(Path("manuscript"), "Abstract", keys, held, moved)
    assert said.endswith(text)
    listed = told(said)["values"]["keys"]
    if len(keys) == 1:
        assert listed == "results.a"
    else:
        assert listed["values"]["last"] == f"results.{keys[-1]}"


@pytest.mark.parametrize(("text", "quote", "asks"), [
    ("t(23) = 2.45, p = 0.12", "adjusted by Holm's method", "The paper says its P values are "
     "adjusted {said}. "),
    ("t(23) = 2.45, p = 0.011", "one-sided {tests}", "The paper says tests are one-sided {said}. "),
])  # fmt: skip
def test_a_question_on_a_p_says_the_line_of_what_it_quotes_as_words(
    text: str, quote: str, asks: str
) -> None:
    """The place of the statement a question quotes: its line in the same file, and in another
    file the path and the line, which hold no word to translate."""
    here, methods = Path("manuscript/main.md"), Path("manuscript/methods.md")
    (test,) = reported_tests(text)
    adjusted = "adjusted" in asks
    for path, place, shown in (
        (here, {"pattern": "line {line}", "values": {"line": 12}}, "line 12"),
        (methods, "manuscript/methods.md:12", "manuscript/methods.md:12"),
    ):
        quoted = Adjusted(path, 12, path.as_posix(), quote)
        found = _p_finding(test, judge(test, 0.05), 0.05, quoted if adjusted else None, here,
                           text, text, None if adjusted else quoted)  # fmt: skip
        assert f'("{quote}", {shown}). P = ' in found.message
        question = told(found.message)
        assert question["pattern"].startswith(asks)
        assert question["values"]["said"] == {
            "pattern": '("{quote}", {place})',
            "values": {"quote": quote, "place": place},
        }
