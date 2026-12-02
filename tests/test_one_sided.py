"""A P a one-sided test explains is a question to the author, in `audit` and in `check`, and a
non-inferiority or an equivalence test's P is held to nothing it is not about (Basile,
2026-12-02, "Ask the author" and "Whole sentence").

The P recomputed from a statistic is the textbook two-sided one. A paper that says once, in
its Methods, that its tests are one-sided, and not again beside each test, had every P of
them given as one that does not fit. A one-sided P is half the two-sided one, or 1 less that
half where the effect went the other way, so a P that is either, over every value the printed
digits allow, is asked about, quoting the statement and its place; any other P stays a
finding. Over 1,937 papers of one journal, 112 of the 1,018 tests whose P did not fit are such a
P in a paper that says so.

A non-inferiority P is tested against a margin: "hazard ratio, 0.95; 95% CI, 0.85 to 1.06;
P<0.001 for noninferiority", as the New England Journal of Medicine writes it, holds no
contradiction. "Non-inferiority" was read as another test's P; "noninferiority" was not.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.audit import audit
from manuscript_guard.auditing import report as sections
from manuscript_guard.auditing.adjusted import ASKED_ADJUSTED, ASKED_ONE_SIDED
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.findings import INFO, WARN
from manuscript_guard.gates import check_recomputed
from manuscript_guard.stats.intervals import p_against, reported_intervals
from manuscript_guard.stats.one_sided import fits, one_sided_tests
from manuscript_guard.stats.reported import judge, reported_tests

#: A Methods section that says its tests are one-sided, then four tests: half the two-sided
#: P, 1 less that half, a P that is neither, and a P that fits two-sided.
ONE_SIDED = ("# Methods\n\nAll tests were one-sided.\n\n# Results\n\nThe groups differed, "
             "t(48) = 2.10, p = .020. They differed the other way, t(507) = -1.93, p = .973. "
             "They differed less, t(48) = 2.10, p = .030. They differed again, "
             "t(48) = 2.10, p = .041.\n")  # fmt: skip
HALF = ("The paper says tests are one-sided (\"All tests were one-sided.\", line 3). P = .020 "
        "is half the 0.0406 to 0.0415 that t(48) = 2.10 gives two-sided. Is it a one-sided P? "
        "If not, check the statistic and the P against the analysis.")  # fmt: skip
REVERSED = ("The paper says tests are one-sided (\"All tests were one-sided.\", line 3). "
            "P = .973 is 1 less half the 0.0535 to 0.0548 that t(507) = -1.93 gives two-sided. "
            "Is it a one-sided P, the effect going the other way? If not, check the statistic "
            "and the P against the analysis.")  # fmt: skip


def audited(tmp_path: Path, text: str, name: str = "paper.md"):
    paper = tmp_path / name
    paper.write_text(text, encoding="utf-8")
    return audit([paper], None)


# ------------------------------------------------------------------------------ the statement


@pytest.mark.parametrize("said", [
    "All tests were one-sided.",
    "We used one-tailed t tests.",
    "Directional hypotheses were tested with one-tailed tests.",
    "Significance was set at the .05 level, one-tailed.",
    # A threshold given with any sign but "=" is the paper's (round 2 of #930).
    "The fMRI threshold was p < .05, one-tailed.",
    "Statistical significance was set at P < .05 (one-tailed).",
    "All tests were one-tailed, and P < .05 was considered significant.",
    "Statistical significance was set at P \N{LESS-THAN OR EQUAL TO} .05 (one-tailed).",
    "Effects with P > .10, one-tailed, were treated as null.",
    "P values are one-sided.",
    "A one-sided alpha of 0.025 was used.",
    "Comparisons with chance were one-tailed.",
    "We used 1-sided tests.",
    "One-tailed tests of the BFI scores were run.",
    "Given our hypotheses, we performed onetailed t tests.",
    "All tests were one\N{NON-BREAKING HYPHEN}sided.",
    "All tests were one\N{EN DASH}sided.",
    "All tests were one-\nsided.",
    "All tests were one\nsided.",
])  # fmt: skip
def test_each_way_of_saying_tests_are_one_sided_is_a_statement(said: str) -> None:
    found = one_sided_tests(f"Methods first. {said} Then results.")
    assert found is not None and " ".join(said.split()) in found.quote, (said, found)


@pytest.mark.parametrize("said", [
    "All tests were two-sided.",
    "Tests were not one-sided.",
    "No one-tailed tests were used.",
    "We used two-sided rather than one-sided tests.",
    "We used two-tailed tests instead of one-tailed tests.",
    "One-sided Bayes factors were computed for each hypothesis.",
    "A one-sided Bayesian test was run.",
    "Parasocial relationships are one-sided.",
    "The debate was one-sided.",
    # One test's own sentence.
    "By a one-tailed test, t(20) = 2.00, p = .030.",
    "The groups differed, z = 2.15, p = .016 (one-sided).",
    "A one-tailed t test gave t(20) = 2.31 (Table 2).",
    # A P's own sentence, beside a statistic the reader knows not, or none (round 1 of #930).
    "The scores correlated, r(48) = .30, one-tailed p = .02.",
    "The effect held (one-tailed p = .03).",
    # Two-sided beside it (round 1 of #930).
    "Two-tailed tests were used, since one-tailed tests inflate type I error.",
    "All tests were two-sided rather than the one-sided tests preregistered.",
    "Tests were two-sided, except for noninferiority, which was tested one-sided.",
])  # fmt: skip
def test_a_negation_a_bayes_factor_and_another_sense_are_no_statement(said: str) -> None:
    assert one_sided_tests(said) is None, said


def test_a_two_sided_exception_in_the_clause_states_nothing() -> None:
    """"Two-sided" or "two-tailed" anywhere in the clause rules it out, though the clause says
    most tests are one-sided (round 2 of #930; DESIGN.md, Known gaps)."""
    for said in ("All hypotheses were tested one-tailed, except the manipulation check, which "
                 "was two-tailed.", "One-tailed tests were used for H1 and H2 and two-tailed "
                 "tests for exploratory analyses."):
        assert one_sided_tests(said) is None, said


def test_one_test_s_own_bound_p_is_read_as_the_paper_s_statement() -> None:
    """Only a P given with "=" is one test's, so one given as a bound beside a statistic the
    reader knows not, or beside none, states the paper's tests one-sided (round 3 of #930;
    DESIGN.md, Known gaps)."""
    for said in ("The scores correlated, r(48) = .30, one-tailed p < .01.",
                 "The effect held (one-tailed p < .001)."):
        assert one_sided_tests(said) is not None, said


def test_a_sign_written_as_an_escape_ends_the_clause() -> None:
    """The ";" of "&lt;" ends a clause, as any ";" does, so the words on the other side of the
    sign are not in the clause of "one-tailed" (rounds 5 and 6 of #930; DESIGN.md, Known
    gaps)."""
    assert one_sided_tests("The threshold was p &lt; .05, one-tailed.") is None
    assert one_sided_tests("Significance was set at p &lt; .05, one-tailed tests.") is not None
    assert one_sided_tests("One-tailed significance was set at p &lt; .05.") is not None


def test_a_threshold_given_with_equals_states_nothing() -> None:
    """A P given with "=" is read as one test's own, a threshold so given among them (round 3
    of #930; DESIGN.md, Known gaps)."""
    assert one_sided_tests("The significance level was set at p = .05, one-tailed.") is None


def test_the_search_goes_on_past_what_is_no_statement() -> None:
    found = one_sided_tests("Relationships are one-sided. Tests were not one-sided at first; "
                            "later tests were one-tailed.")  # fmt: skip
    assert found is not None and "later tests were one-tailed" in found.quote


@pytest.mark.parametrize("said", [
    "We had 97% power at a one-tailed alpha of .05.",
    "A one-tailed test against chance was run for one group.",
    "Two one-sided tests were run for equivalence.",
])  # fmt: skip
def test_a_one_sided_statement_is_read_by_its_words_alone(said: str) -> None:
    """The limits of exact words (DESIGN.md, Known gaps): a power calculation's alpha, a
    single test, and an equivalence procedure are each read as a statement, so a P that is
    half the two-sided one is asked about and not found."""
    assert one_sided_tests(said) is not None


@pytest.mark.parametrize("said", [
    "One-tailed tests showed no difference.",
    "Directional tests were used.",
])  # fmt: skip
def test_a_negated_clause_and_a_directional_test_state_nothing(said: str) -> None:
    """A word of negation undoes a statement wherever it is in its clause, though it says
    something else, and "directional" is no word of the list (DESIGN.md, Known gaps): the
    paper's tests stay findings."""
    assert one_sided_tests(said) is None


# ------------------------------------------------------------------------------ the arithmetic


@pytest.mark.parametrize(("text", "said"), [
    ("t(48) = 2.10, p = .020", "half"),
    ("t(507) = -1.93, p = .973", "reversed"),
    ("z = 2.15, p = .016", "half"),
    ("z = -0.42, p = .663", "reversed"),
    ("F(1, 164) = 7.42, p = .004", "half"),
    ("chi2(1) = 4.00, p = .023", "half"),
    ("t(14.53) = 2.51, p = .012", "half"),
    ("z = 4.10, P = 2.1 x 10^-5^", "half"),
    # Neither half nor 1 less half.
    ("t(48) = 2.10, p = .030", None),
    ("t(48) = 2.10, p = .97", None),
    # An F of two degrees of freedom, and 1 less the half of an F's, are no one-sided P.
    ("F(2, 45) = 3.21, p = .025", None),
    ("F(1, 164) = 7.42, p = .996", None),
    ("chi2(2) = 4.00, p = .068", None),
    # A bound, or a P printed to one decimal, stands for too much to be half of anything.
    ("t(48) = 1.80, p < .05", None),
    ("t(48) = 1.80, p = 0.0", None),
    ("t(193) = 4.49, p = 1", None),
])  # fmt: skip
def test_a_one_sided_p_is_half_the_two_sided_one_or_one_less_that(
    text: str, said: str | None
) -> None:
    (test,) = reported_tests(text)
    verdict = judge(test)
    assert verdict is not None and verdict.inconsistent, text
    assert fits(test, verdict) == said, text


# ---------------------------------------------------------------------------------- the audit


def test_a_one_sided_paper_asks_of_the_half_and_finds_the_rest(tmp_path: Path) -> None:
    report = audited(tmp_path, ONE_SIDED)
    assert [(d.code, d.line, d.message) for d in report.arithmetic_asked] == [
        (ASKED_ONE_SIDED, 7, HALF), (ASKED_ONE_SIDED, 7, REVERSED)]  # fmt: skip
    assert [d.context for d in report.arithmetic_asked] == [
        "t(48) = 2.10, p = .020", "t(507) = -1.93, p = .973"]  # fmt: skip
    (found,) = report.disagreements
    assert found.message.endswith("and the text says P = .030")


def test_with_no_statement_each_is_a_finding(tmp_path: Path) -> None:
    report = audited(tmp_path, ONE_SIDED.replace("All tests were one-sided.", "We tested."))
    assert report.arithmetic_asked == [] and len(report.disagreements) == 3


def test_a_statement_in_the_reference_list_is_none(tmp_path: Path) -> None:
    text = ONE_SIDED.replace("All tests were one-sided.", "We tested.") + (
        "\n# References\n\n1. Freedman LS. An analysis of the controversy over classical "
        "one-sided tests. Clin Trials. 2008;5:635-40.\n")  # fmt: skip
    assert audited(tmp_path, text).arithmetic_asked == []


def test_a_statement_after_the_tests_holds(tmp_path: Path) -> None:
    text = ONE_SIDED.replace("All tests were one-sided.", "We tested.") + (
        "\n# Discussion\n\nOne-tailed P values are given throughout.\n")  # fmt: skip
    assert [d.code for d in audited(tmp_path, text).arithmetic_asked] == [ASKED_ONE_SIDED] * 2


def test_an_adjusted_paper_s_larger_p_is_asked_of_as_adjusted(tmp_path: Path) -> None:
    """Where a paper says both, a P larger than its statistic gives is asked about as an
    adjusted one, as before, and one that is half of it as a one-sided one."""
    text = ONE_SIDED.replace("All tests were one-sided.", "All tests were one-sided. P values "
                             "were Holm-adjusted.")  # fmt: skip
    assert [d.code for d in audited(tmp_path, text).arithmetic_asked] == [
        ASKED_ONE_SIDED, ASKED_ADJUSTED]  # fmt: skip


def test_a_test_called_one_sided_in_its_own_sentence_lets_off_no_other(tmp_path: Path) -> None:
    """A paper that calls one test one-tailed says nothing of the rest, which are two-sided for
    all it says: its half P stays a finding."""
    text = ONE_SIDED.replace("All tests were one-sided.", "We tested.").replace(
        "t(48) = 2.10, p = .030", "t(48) = 2.10, p = .030, one-tailed")  # fmt: skip
    report = audited(tmp_path, text)
    assert report.arithmetic_asked == [] and len(report.disagreements) == 2


def test_a_one_tailed_p_beside_another_statistic_lets_off_no_test(tmp_path: Path) -> None:
    """Round 1 of #930: an r's one-tailed P said the paper's t tests were one-sided too."""
    text = ("# Methods\n\nWe tested.\n\n# Results\n\nThe scores correlated, r(48) = .30, "
            "one-tailed p = .02. The groups differed, t(48) = 2.10, p = .020.\n")  # fmt: skip
    report = audited(tmp_path, text)
    assert report.arithmetic_asked == [] and len(report.disagreements) == 1


def test_saying_so_beside_the_test_ends_the_question(tmp_path: Path) -> None:
    text = ONE_SIDED.replace("t(48) = 2.10, p = .020", "t(48) = 2.10, one-sided p = .020")
    assert len(audited(tmp_path, text).arithmetic_asked) == 1


def test_a_latex_paper_s_statement_in_another_file_holds(tmp_path: Path) -> None:
    (tmp_path / "methods.tex").write_text(
        "\\section{Methods}\nAll tests were one-sided.\n", encoding="utf-8")
    paper = tmp_path / "main.tex"
    paper.write_text(
        "\\documentclass{article}\n\\begin{document}\n\\input{methods}\n\\section{Results}\n"
        "The groups differed, $t(48) = 2.10$, $p = .020$.\n\\end{document}\n",
        encoding="utf-8")  # fmt: skip
    (asked,) = audit([paper], None, found_tex=[tmp_path / "methods.tex"]).arithmetic_asked
    assert asked.code == ASKED_ONE_SIDED
    assert '("All tests were one-sided.", methods.tex, line 2)' in asked.message, asked


def test_the_supplement_s_statement_is_not_another_paper_s(tmp_path: Path) -> None:
    """Two files given are two papers: what one says of its tests lets off no test of the
    other."""
    first, second = tmp_path / "first.md", tmp_path / "second.md"
    first.write_text("# Methods\n\nAll tests were one-sided.\n", encoding="utf-8")
    second.write_text(ONE_SIDED.replace("All tests were one-sided.", "We tested."),
                      encoding="utf-8")  # fmt: skip
    assert audit([first, second], None).arithmetic_asked == []


def test_the_question_is_an_item_the_json_marks_and_strict_does_not_count(
    tmp_path: Path, capsys
) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text("# Abstract\n\nWe compared two groups.\n\n" + ONE_SIDED, encoding="utf-8")
    assert main(["audit", str(paper), "--strict", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    asked = [f for f in said["findings"] if f["code"] == ASKED_ONE_SIDED]
    assert len(asked) == 2
    for one in asked:
        assert one["question"] is True and one["counted"] is False
        assert one["severity"] == INFO and one["section"] == sections.ARITHMETIC
    assert len({one["key"] for one in asked}) == 2
    assert said["counts"]["asked_p_one_sided"] == 2
    assert said["counts"]["asked_p_adjusted"] == 0 and said["counts"]["asked_share_weighted"] == 0


def test_the_draft_says_the_question_in_a_referee_s_words(tmp_path: Path) -> None:
    from manuscript_guard.auditing import draft

    said = draft.for_audit(audited(tmp_path, ONE_SIDED), [], lambda path: path.name)
    assert "the author is asked whether it is a one-sided P" in said


# ---------------------------------------------------------------------------------- the check


def _checked(project: Path, *sentences: str) -> list:
    """What G8 says of the P values of the example with these sentences at its end."""
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8") + "\n"
                       + "\n\n".join(sentences) + "\n", encoding="utf-8")  # fmt: skip
    loaded, _report = load_project(project)
    namespace, results, _literature, _rest = load_namespace(loaded)
    return [f for f in check_recomputed(loaded, namespace, results).findings
            if f.code in ("p-inconsistent", "p-decision-error")]  # fmt: skip


def test_check_asks_of_the_half_and_warns_of_the_rest(project: Path) -> None:
    found = _checked(project, "All tests were one-sided.",
                     "They differed, t(48) = 2.10, p = .020.",
                     "Less so, t(48) = 2.10, p = .030.")  # fmt: skip
    assert [(f.question, f.severity) for f in found] == [(True, INFO), (False, WARN)]
    assert "The paper says tests are one-sided" in found[0].message
    assert "one-sided" in found[0].hint


def test_check_reads_the_statement_in_the_supplement(project: Path) -> None:
    supplement = project / "manuscript" / "supplementary"
    supplement.mkdir(exist_ok=True)
    (supplement / "S1.md").write_text("# Supplement\n\nAll tests were one-sided.\n",
                                      encoding="utf-8")  # fmt: skip
    found = _checked(project, "We tested.", "They differed, t(48) = 2.10, p = .020.")
    assert [f.question for f in found] == [True]


# ---------------------------------------------- an equivalence test, and a non-inferiority P


@pytest.mark.parametrize("said", [
    "The equivalence test gave t(98) = 3.20, p = .999.",
    "In a test of equivalence, t(98) = 3.20, p = .999.",
    "By equivalence testing, t(98) = 3.20, p = .999.",
    "With TOST, t(98) = 3.20, p = .999.",
    "Within the equivalence bounds, t(98) = 3.20, p = .999.",
    "The noninferiority test gave z = 3.20, p = .999.",
    "For non-inferiority, z = 3.20, p = .999.",
    "The drug was noninferior, z = 3.20, p = .999.",
    "a onetailed t(23) = 2.45, p = .011",
    "a 1-sided t(23) = 2.45, p = .011",
    "a one\N{NON-BREAKING HYPHEN}tailed t(23) = 2.45, p = .011",
])  # fmt: skip
def test_a_test_against_a_margin_is_not_judged(said: str) -> None:
    (test,) = reported_tests(said)
    assert test.quiet and judge(test) is None, said


@pytest.mark.parametrize("said", [
    "Semantic equivalence was rated, t(98) = 3.20, p = .999.",
    "Equivalence classes differed, t(98) = 3.20, p = .999.",
])  # fmt: skip
def test_the_word_equivalence_alone_lets_off_no_test(said: str) -> None:
    (test,) = reported_tests(said)
    assert not test.quiet and judge(test).inconsistent, said


@pytest.mark.parametrize("said", [
    "(hazard ratio, 0.95; 95% CI, 0.85 to 1.06; P<0.001 for noninferiority)",
    "(hazard ratio, 0.95; 95% CI, 0.85 to 1.06; P=0.002 for noninferiority; P=0.35 for "
    "superiority)",
    "(risk ratio 1.02 [95% CI 0.90-1.15]; noninferiority P < 0.001)",
    "(hazard ratio 0.95; 95% CI 0.85 to 1.06; P<0.001 for non-inferiority)",
    "Drug A was noninferior to drug B (HR 0.95; 95% CI, 0.85 to 1.06; P<0.001).",
    "Drug A met the criterion for non-inferiority (HR 0.95; 95% CI 0.85 to 1.06; P<0.001).",
    "Drug A was non\N{NON-BREAKING HYPHEN}inferior (HR 0.95; 95% CI 0.85 to 1.06; P<0.001).",
    "In the equivalence test, HR 0.95 (95% CI 0.85 to 1.06), P < 0.001.",
    "It stayed within the equivalence margin (HR 0.95; 95% CI 0.85 to 1.06; P<0.001).",
    # A non-inferiority that was not shown.
    "Drug A was not noninferior to drug B (HR 1.40; 95% CI 1.10 to 1.78; P=0.40).",
])  # fmt: skip
def test_a_p_against_a_margin_is_not_held_to_its_interval(said: str) -> None:
    (interval,) = reported_intervals(said)
    assert p_against(interval) is None, said


@pytest.mark.parametrize("said", [
    "Drug A was better (HR 0.95; 95% CI 0.85 to 1.06; P<0.001).",
    "Drug A was inferior to drug B (HR 0.95; 95% CI 0.85 to 1.06; P<0.001).",
    "Equivalence was not studied (HR 0.95; 95% CI 0.85 to 1.06; P<0.001).",
    "Drug A was noninferior. It also cut deaths (HR 0.95; 95% CI 0.85 to 1.06; P<0.001).",
])  # fmt: skip
def test_a_p_in_a_sentence_of_no_margin_is_held_to_its_interval(said: str) -> None:
    (interval,) = reported_intervals(said)
    assert p_against(interval) is not None, said


def test_a_mismatch_in_a_non_inferiority_sentence_is_not_found() -> None:
    """The cost of reading the whole sentence (Basile, 2026-12-02; DESIGN.md, Known gaps): a
    superiority P that its interval contradicts is not found beside "noninferior"."""
    (interval,) = reported_intervals("Drug A was noninferior, and superior too (HR 0.95; 95% "
                                     "CI 0.85 to 1.06; P=0.01).")  # fmt: skip
    assert p_against(interval) is None


def test_a_test_named_for_equivalence_stands_its_sentence_down() -> None:
    """pdf-biol-C1's "Rutgers Acquired Equivalence Test" is no test of equivalence, and its
    sentence's statistic is left unjudged all the same (DESIGN.md, Known gaps)."""
    (test,) = reported_tests("On the Acquired Equivalence Test, t(98) = 3.20, p = .999.")
    assert test.quiet and judge(test) is None


def test_a_claim_beyond_its_interval_is_said_beside_a_non_inferiority_p() -> None:
    """The words of a sentence are held to its interval as before: "noninferiority" names no
    other test to them, as on main."""
    from manuscript_guard.stats.interval_words import worded

    (said,) = worded("Use increased the risk of bleeding (HR 1.31, 95% CI 0.92 to 1.86; "
                     "P<0.001 for noninferiority).")  # fmt: skip
    assert said.code == "claim-beyond-interval"


def test_an_estimate_outside_its_interval_is_found_in_a_non_inferiority_sentence() -> None:
    """Only the P is let off: the estimate is held to its interval as before."""
    from manuscript_guard.stats.intervals import asymmetry, outside_interval

    (outside,) = reported_intervals("Drug A was noninferior (HR 1.95; 95% CI 0.85 to 1.06; "
                                    "P<0.001).")  # fmt: skip
    assert outside_interval(outside)
    (lopsided,) = reported_intervals("Drug A was noninferior (HR 0.88; 95% CI 0.85 to 1.36; "
                                     "P<0.001).")  # fmt: skip
    assert asymmetry(lopsided) > 0.3
