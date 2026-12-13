"""The emitter, which is the one channel a number may enter the manuscript through.

It had no direct tests, and an adversarial review found what that cost: `display` was
returned verbatim with no relation to its value, and table cells were `str()`-ed and
compared to nothing. "Formatting is fixed where the number is computed" and "tables are
emitted, not written" were both satisfied by *calling* the emitter, while the numbers were
still typed by hand.

Every test here names the escape it closes.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from manuscript_guard.contracts.values import DisplayError
from manuscript_guard.digests import input_digest, read_digest, sha256_of
from manuscript_guard.emit import Emitter


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    (root / "analysis").mkdir(parents=True)
    (root / "results").mkdir()
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "T"\nenglish_variant: en-GB\n', encoding="utf-8"
    )
    (root / "analysis" / "run.py").write_text("# analysis\n", encoding="utf-8")
    return root


def emitter(scratch: Path) -> Emitter:
    return Emitter(scratch / "analysis" / "run.py", root=scratch)


@pytest.mark.parametrize("real", [False, True])
def test_a_plan_frozen_on_synthetic_inputs_only_says_so(scratch: Path, real: bool) -> None:
    """Round 1 of #390: a dry run on simulated data froze the plan like any other, and G12
    took its day for the study's first results."""
    (scratch / "design").mkdir()
    (scratch / "design" / "plan.md").write_text("# Analysis plan\n", encoding="utf-8")
    for name in ("simulated.csv", "codes.csv"):
        (scratch / name).write_text("x\n1\n", encoding="utf-8")
    em = emitter(scratch)
    em.add_input("simulated.csv", synthetic=True)
    em.add_input("codes.csv", synthetic=not real)
    em.value("n", 1)
    em.write()
    kept = json.loads((scratch / "design" / "plan.frozen.yaml").read_text(encoding="utf-8"))
    assert kept.get("synthetic") is (None if real else True)


#: What the results folder holds before the first write of a result, as text, and whether a
#: plan kept by that write came late: each kind of file `emit.results_written` reads, held the
#: same by the R emitter (`test_r_emitter.py`).
ON_DISK = {
    "nothing": (None, False),
    "counts": ('{"values": {"feasibility.n_reports": {"value": 4000}}}', False),
    "no value": ('{"values": []}', False),
    "a result": ('{"values": {"ror.point": {"value": 3.2}}}', True),
    "a table": ('{"values": {}, "tables": {"t": {"columns": ["a"], "rows": [["b"]]}}}', True),
    "unreadable": ("{", True),
    "values not a mapping": ('{"values": ["a"]}', True),
    "its own earlier results": ('{"values": {"n": {"value": 1}}}', True),
}  # fmt: skip


@pytest.mark.parametrize("kind", list(ON_DISK))
def test_a_plan_kept_when_results_were_already_written_says_it_came_late(
    scratch: Path, kind: str
) -> None:
    """A plan written after a first run, or a copy deleted and kept again, could not be told
    from one written first (DESIGN.md, Known gaps closed, "A frozen plan holds the plan of
    the first run, whenever that was"). Asked before the write, which replaces the script's
    own results of a run before: results already on disk, or a file there that does not
    read, make the copy say it came late (Basile, 2026-12-14)."""
    from manuscript_guard.emit import results_written

    (scratch / "design").mkdir()
    (scratch / "design" / "plan.md").write_text("# Analysis plan\n", encoding="utf-8")
    text, late = ON_DISK[kind]
    if text is not None:
        name = "run.json" if kind == "its own earlier results" else "00_before.json"
        (scratch / "results" / name).write_text(text, encoding="utf-8")
    assert results_written(scratch / "results") is late
    em = emitter(scratch)
    em.value("n", 1)
    em.write()
    kept = json.loads((scratch / "design" / "plan.frozen.yaml").read_text(encoding="utf-8"))
    assert kept.get("late") is (True if late else None)


@pytest.mark.parametrize("spelt", ["absolute", "other capitals"])
def test_a_synthetic_input_spelt_otherwise_than_it_is_recorded_is_synthetic(
    scratch: Path, spelt: str
) -> None:
    """F07 of the Known-gaps triage: whether every input is synthetic was asked of each input
    as it was written, and `synthetic` names them as they are recorded, so one declared by its
    full path, as `vault_input` declares a synthetic copy, or in other capitals than the
    disk's, froze the plan as a run on the real data."""
    frozen = _planned(scratch)
    (scratch / "data").mkdir()
    (scratch / "data" / "simulated.csv").write_text("x\n1\n", encoding="utf-8")
    if spelt == "other capitals" and not (scratch / "DATA" / "Simulated.csv").exists():
        pytest.skip("a file system that tells case apart")
    em = emitter(scratch)
    em.add_input(scratch / "data" / "simulated.csv" if spelt == "absolute"
                 else "DATA/Simulated.csv", synthetic=True)  # fmt: skip
    em.value("n", 1)
    em.write()
    assert json.loads(frozen.read_text(encoding="utf-8")).get("synthetic") is True


def _planned(scratch: Path) -> Path:
    (scratch / "design").mkdir()
    (scratch / "design" / "plan.md").write_text("# Analysis plan\n", encoding="utf-8")
    return scratch / "design" / "plan.frozen.yaml"


def test_a_write_of_what_the_data_hold_does_not_freeze_the_plan(scratch: Path) -> None:
    """#808: the feasibility script the analysis-plan skill asks for wrote the first results,
    so the plan froze before the counts it was to be settled on were in it, and writing them
    in was `plan-changed-after-results`. A write of `feasibility.` and `quality.` keys only
    keeps no copy; the first write of any other key keeps the plan as it stands then."""
    frozen = _planned(scratch)
    em = emitter(scratch)
    em.value("feasibility.n_reports", 4000, quoted=False)
    em.value("quality.age.missing", 12, quoted=False)
    em.write()
    assert not frozen.exists()
    settled = "# Analysis plan\n\nSettled on the counts.\n"
    (scratch / "design" / "plan.md").write_bytes(settled.encode())
    em = emitter(scratch)
    em.value("feasibility.n_reports", 4000, quoted=False)
    em.value("ror.n", 412)
    em.write()
    assert json.loads(frozen.read_text(encoding="utf-8"))["plan"] == settled


def test_the_data_checks_emit_under_the_prefix_that_freezes_nothing() -> None:
    from manuscript_guard import quality
    from manuscript_guard.emit import QUALITY

    assert quality.PREFIX == QUALITY


def test_a_write_of_no_key_does_not_freeze_the_plan(scratch: Path) -> None:
    """A fragment that declares a variable and emits nothing holds no result either."""
    frozen = _planned(scratch)
    em = emitter(scratch)
    em.variable("age", "continuous", label="Age")
    em.write()
    assert not frozen.exists()


@pytest.mark.parametrize(
    "key",
    ["feasibility", "feasibility_n", "qualityx.rows", "cohort.n", "cohort.feasibility.n"],
)
def test_a_key_outside_the_counts_freezes_the_plan(scratch: Path, key: str) -> None:
    frozen = _planned(scratch)
    em = emitter(scratch)
    em.value("feasibility.n_reports", 4000, quoted=False)
    em.value(key, 1, quoted=False)
    em.write()
    assert frozen.exists()


def test_a_model_beside_the_counts_freezes_the_plan(scratch: Path) -> None:
    """A model holds estimates, and emits none of them as a value."""
    pandas = pytest.importorskip("pandas")
    smf = pytest.importorskip("statsmodels.formula.api")
    frozen = _planned(scratch)
    em = emitter(scratch)
    em.value("feasibility.n_reports", 4000, quoted=False)
    data = pandas.DataFrame({"x": range(9), "y": [n * n for n in range(9)]})
    em.model("fit", smf.ols("y ~ x", data).fit(), name="Fit")
    em.write()
    assert frozen.exists()


def test_a_dataset_declared_beside_the_counts_freezes_the_plan(scratch: Path) -> None:
    """It is emitted as values under `dataset.`, a key outside the two (round 1 of #883)."""
    frozen = _planned(scratch)
    (scratch / "extract.csv").write_text("x\n1\n", encoding="utf-8")
    em = emitter(scratch)
    em.value("feasibility.n_reports", 4000, quoted=False)
    em.dataset("extract", "extract.csv", extracted="2026-11-01",
               fingerprint=sha256_of(scratch / "extract.csv")[:12])  # fmt: skip
    em.write()
    assert frozen.exists()


def test_a_table_beside_the_counts_freezes_the_plan(scratch: Path) -> None:
    """A table's key has no dot, so none is a feasibility one, as the design round reads them
    (`panel.prompt`)."""
    frozen = _planned(scratch)
    em = emitter(scratch)
    em.value("feasibility.n_reports", 4000, quoted=False)
    em.table("reports", ["Reports"], [[em.cell("{}", "feasibility.n_reports")]])
    em.write()
    assert frozen.exists()


# ---------------------------------------------------------------- display


def test_a_float_must_say_how_it_rounds(scratch: Path) -> None:
    with pytest.raises(DisplayError, match="rounds it identically"):
        emitter(scratch).value("ror", 3.4211)


@pytest.mark.parametrize(
    "display",
    [
        # The attack: one call publishing a fabricated estimate and a fabricated interval.
        "3.84 (95% CI 2.10 to 7.02)",
        "3.84",
        "9.99",
        "1.0",
    ],
)
def test_a_display_must_be_a_rendering_of_its_own_value(scratch: Path, display: str) -> None:
    """The check is on the number, not on prose style.

    A trailing unit is allowed and may be wordy — "per patient-year" is a real unit — so
    what disqualifies a display is the value it reads as, or a second number in it. That is
    enough: an interval and a wrong estimate are both refused, and no legitimate unit is.
    """
    with pytest.raises(DisplayError):
        emitter(scratch).value("ror", 0.9487, display=display)


@pytest.mark.parametrize(
    ("value", "display"),
    [
        (0.9487, "0.95"),
        (3.4211, "3.42"),
        (41200, "41,200"),
        (41200, "41 200"),
        (12.4, "12.4%"),
        (-3.2, "-3.2"),
        (0.0000312, "3.12e-5"),
        ("2015-2024", "2015-2024"),  # a label is its own display
    ],
)
def test_an_honest_display_is_accepted(scratch: Path, value: object, display: str) -> None:
    em = emitter(scratch)
    em.value("k", value, display=display)
    assert em.document()["values"]["k"]["display"] == display


@pytest.mark.parametrize(
    ("value", "display"),
    [(0.0000004, "<0.001"), (0.0000004, "< 0.001"), (1200, ">1000"), (0.04, "≤0.05")],
)
def test_a_comparator_display_is_accepted_when_the_value_is_on_that_side(
    scratch: Path, value: float, display: str
) -> None:
    """A rounded p-value is written "<0.001", and that is the honest rendering of a number
    too small to state. Needed once thresholds stopped being conventions outside Methods:
    a reported p-value must be bound, so it must be emittable."""
    em = emitter(scratch)
    em.value("p", value, display=display)
    assert em.document()["values"]["p"]["display"] == display


@pytest.mark.parametrize(
    ("value", "display"),
    [(0.661, ".661"), (-0.05, "−.05"), (0.0000004, "< .001"), (0.9996, "> .999")],
)
def test_a_display_without_the_leading_zero_is_accepted(
    scratch: Path, value: float, display: str
) -> None:
    """APA style prints a p-value or a correlation, which cannot exceed one, without the
    leading zero: ".661", "< .001". The display was refused as "not a rendering of 0.661",
    so a paper written for an APA journal could not bind its p-values at all (a study's
    whole Results, the athlete-leakage paper)."""
    em = emitter(scratch)
    em.value("p", value, display=display)
    assert em.document()["values"]["p"]["display"] == display


@pytest.mark.parametrize(
    ("value", "display"), [(0.661, ".561"), (0.661, ".67"), (1.661, ".661"), (0.4, "< .001")]
)
def test_a_display_without_the_leading_zero_is_still_held_to_its_value(
    scratch: Path, value: float, display: str
) -> None:
    with pytest.raises(DisplayError):
        emitter(scratch).value("p", value, display=display)


@pytest.mark.parametrize(("value", "display"), [(0.4, "<0.001"), (900, ">1000")])
def test_a_comparator_display_is_refused_when_it_is_untrue(
    scratch: Path, value: float, display: str
) -> None:
    with pytest.raises(DisplayError):
        emitter(scratch).value("p", value, display=display)


@pytest.mark.parametrize(
    "value", ["12.34 (95% CI 8.00 to 19.00)", "9999", "ROR 5.12", "42 cases"]
)
def test_a_string_value_may_not_smuggle_a_number(scratch: Path, value: str) -> None:
    """A string value is its own display, and nothing looked inside it.

    So the hole closed on the `display=` route stayed open one line away: one call published
    a fabricated estimate and a fabricated interval, quoted through an ordinary binding,
    with every gate green. `_cell` already refused a numeric string in a table for exactly
    this reason; `value()` did not.
    """
    with pytest.raises(DisplayError, match="no gate can trace"):
        emitter(scratch).value("ror.headline", value)


@pytest.mark.parametrize("value", ["2015-2024", "2019", "CYP2C19", "Cohort A", "no events"])
def test_a_genuine_label_still_passes(scratch: Path, value: str) -> None:
    """Periods, years and names carry digits and are not measurements.

    Accepted without a flag, because making every study period declare itself would teach
    authors to set the flag everywhere, which is the same as not having it.
    """
    em = emitter(scratch)
    em.value("k", value)
    assert em.document()["values"]["k"]["display"] == value


def test_label_is_the_deliberate_escape(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("k", "12.34 (95% CI 8.00 to 19.00)", label=True)
    assert em.document()["values"]["k"]["label"] is True


# ---------------------------------------------------------------- table furniture


def test_a_caption_is_checked_like_a_cell(scratch: Path) -> None:
    """Captions and column headers render with the table and were checked by nothing."""
    em = emitter(scratch)
    em.table(
        "t",
        ["Group", "n"],
        [["Exposed", 77]],
        caption="Underlying the reporting odds ratio of 12.34 (95% CI 8.00 to 19.00).",
    )
    with pytest.raises(DisplayError, match="caption"):
        em.document()


def test_a_column_header_is_checked_like_a_cell(scratch: Path) -> None:
    em = emitter(scratch)
    em.table("t", ["Group", "Hepatic injury (n = 9999)"], [["Exposed", 77]])
    with pytest.raises(DisplayError, match="column 1 header"):
        em.document()


def test_a_caption_built_from_emitted_values_passes(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("ror.point", 3.8439, digits=2)
    em.table("t", ["Group", "n"], [["Exposed", 77]], caption="Reporting odds ratio 3.84.")
    assert em.document()["tables"]["t"]["caption"] == "Reporting odds ratio 3.84."


def test_a_caption_can_carry_a_computed_value(scratch: Path) -> None:
    """A caption was `str | None`, stored raw, so a count in it could only be typed.

    The typed count was then refused as typed and a `Composed` failed with "'Composed' object
    is not iterable", so the only way left was to move the sentence out of the caption into
    the prose. A study did exactly that with three captions. Headers had the same gap and
    were fixed by sending them through the cell formatter; the caption now goes the same way.
    """
    from manuscript_guard.classify import Classifier
    from manuscript_guard.contracts import load_results
    from manuscript_guard.gates.numbers import _emitted_tables

    em = emitter(scratch)
    em.table(
        "t",
        ["Group", "n"],
        [["Exposed", 77]],
        caption=em.cell("Reports by group, of {} reports in all.", 4000),
    )
    spec = em.document()["tables"]["t"]
    assert spec["caption"] == "Reports by group, of 4000 reports in all."
    assert {
        "caption": True,
        "template": "Reports by group, of {} reports in all.",
        "parts": ["4000"],
    } in spec["composed"]
    write(em)

    # And the gate, reading the file rather than the emitter, verifies it the same way.
    results, report = load_results(scratch / "results")
    assert report.ok, report.render()
    assert results.tables["t"].caption == "Reports by group, of 4000 reports in all."
    assert not _emitted_tables(results, Classifier.load()).findings


def test_a_caption_composed_from_an_interval_passes(scratch: Path) -> None:
    """Several numbers in one caption are the case the typed-composite rule exists for."""
    em = emitter(scratch)
    em.table(
        "t",
        ["Group", "n"],
        [["Exposed", 77]],
        caption=em.cell(
            "Underlying the reporting odds ratio of {} (95% CI {} to {}).",
            (12.344, 2), (8.0, 2), (19.0, 2),
        ),
    )
    write(em)
    assert em.document()["tables"]["t"]["caption"] == (
        "Underlying the reporting odds ratio of 12.34 (95% CI 8.00 to 19.00)."
    )


def test_a_count_typed_into_a_caption_template_is_refused(scratch: Path) -> None:
    """The exemption covers what the emitter formatted, not what the script typed round it."""
    em = emitter(scratch)
    em.table("t", ["Group", "n"], [["Exposed", 77]], caption=em.cell("{} of 412 reports.", 77))
    with pytest.raises(DisplayError, match="caption of table 't'.*'412'"):
        write(em)


def test_a_single_published_value_can_be_a_caption_part(scratch: Path) -> None:
    """A number handed straight to `caption=` is formatted like a numeric cell."""
    em = emitter(scratch)
    em.table("t", ["Group", "n"], [["Exposed", 77]], caption=4000)
    write(em)
    assert em.document()["tables"]["t"]["caption"] == "4000"


@pytest.mark.parametrize("where", ["caption", "header"])
def test_a_bare_float_caption_or_header_is_told_to_compose_it(
    scratch: Path, where: str
) -> None:
    """F07 of the Known-gaps triage: the table's `digits=` reaches the body's cells only,
    and a float caption or header was refused with advice to pass `digits=` to table(), which
    it already had. It is told to compose it, and `Emitter.table`'s docstring says the
    table's digits round the body only."""
    em = emitter(scratch)
    # The other side: the same float in the body is rounded by the table's `digits=`, and a
    # float there with none is still told to pass them.
    em.table("body", ["Group", "x"], [["Exposed", 3.8439]], digits=2)
    assert em.document()["tables"]["body"]["rows"][0][1] == "3.84"
    with pytest.raises(DisplayError, match="Pass `digits=` to table"):
        em.table("bare", ["Group", "x"], [["Exposed", 3.8439]])
    # A Composed, a string and an int take what a cell takes.
    em.table("fine", ["Group", em.cell("x ({})", (3.8439, 2))], [["a", 1]], caption=4000)
    columns = ["Group", 3.84] if where == "header" else ["Group", "x"]
    caption = 3.84 if where == "caption" else None
    with pytest.raises(DisplayError) as refused:
        em.table("t", columns, [["Exposed", 3.8439]], caption=caption, digits=2)
    named = "caption of table 't'" if where == "caption" else "table 't' column 1 header"
    assert str(refused.value) == (
        f"{named}: a float needs `display` or `digits` so that every place it is quoted "
        "rounds it identically. The table's `digits=` rounds the cells of its body only: "
        'compose this one, as em.cell("{}", (value, digits))'
    )
    said = " ".join((Emitter.table.__doc__ or "").split())
    assert "the table's `digits=` rounds the body only" in said


@pytest.mark.parametrize(
    ("where", "match"),
    [
        ("caption", "caption of table 't'"),
        ("header", "column 1 header"),
        ("cell", "row 0 column 0"),
        ("template", "row 0 column 1"),
    ],
)
def test_a_binding_left_in_emitted_table_text_is_refused(
    scratch: Path, where: str, match: str
) -> None:
    """Bindings are resolved in the manuscript's prose, never inside emitted content.

    A study's analysis emitted three captions still holding its own placeholders, like
    `{{pc.design.gestural_follow_up.min_duration_minutes}}`. The emitter accepted them,
    `check` reported nothing, and `build` printed the braces in the .docx, where a reviewer
    found them. Inside a table a binding can only ever print literally, so it is refused.
    """
    binding = "{{pc.design.follow_up.min_minutes}}"
    em = emitter(scratch)
    caption = f"Follow-up of at least {binding} minutes." if where == "caption" else None
    header = f"n ({binding})" if where == "header" else "n"
    label = f"Exposed {binding}" if where == "cell" else "Exposed"
    # In a template the braces are doubled, because `str.format` reads one pair as a slot.
    count = em.cell("{} {{{{rv10.bootstrap.n}}}}", 77) if where == "template" else 77
    em.table("t", ["Group", header], [[label, count]], caption=caption)
    with pytest.raises(DisplayError, match=rf"{match}.*binding"):
        write(em)


@pytest.mark.parametrize(
    ("where", "match"), [("cell", "table 't' row 0 column 1"), ("caption", "caption of table 't'")]
)
def test_a_doubled_brace_in_a_template_is_kept_and_refused_as_a_binding(
    scratch: Path, where: str, match: str
) -> None:
    """F07 of the Known-gaps triage: `Composed.render` filled the template with
    `str.format`, which printed `{{a.b}}` as "{a.b}" where `tables.rebuilt` keeps the
    doubled brace, so a cell or a caption so composed never rebuilt to itself and was refused
    as `composition-does-not-match`. It is filled as `rebuilt` and the R emitter split it, and
    refused for what it is, a binding. A brace that is no `{}` is text, and a template whose
    `{}` are not as many as its parts is still `str.format`'s."""
    from manuscript_guard.tables import rebuilt

    em = emitter(scratch)
    brace = em.cell("n ({{a.b}}, {})", 5)
    assert brace.render("x") == ("n ({{a.b}}, 5)", ["5"])
    assert rebuilt({"template": brace.template, "parts": ["5"]}) == "n ({{a.b}}, 5)"
    assert em.cell("{} of {n} [{}]", 5, 7).render("x") == ("5 of {n} [7]", ["5", "7"])
    assert em.cell("{} of {{n}}", 5, 7).render("x") == ("5 of {n}", ["5", "7"])
    if where == "cell":
        em.table("t", ["Group", "n"], [["Exposed", brace]])
    else:
        em.table("t", ["Group", "n"], [["Exposed", 77]], caption=brace)
    with pytest.raises(DisplayError) as refused:
        write(em)
    assert str(refused.value).startswith(
        f"{match}: 'n ({{{{a.b}}}}, 5)' holds the binding {{{{a.b}}}}"
    )
    assert "rebuild to" not in str(refused.value)


def test_a_latex_binding_in_emitted_table_text_is_escaped_and_reported_by_nothing(
    scratch: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A binding in emitted table text is found in its
    Markdown form only"): a cell holding `\\mg{results.x}`, a LaTeX project's binding, is
    emitted, nothing that reads a fragment's table reports it, and the LaTeX build escapes it
    to print as typed; the same cell holding `{{results.x}}` is `binding-in-table`."""
    from manuscript_guard.build.latex_values import tabular
    from manuscript_guard.classify import Classifier
    from manuscript_guard.contracts.results import Table
    from manuscript_guard.tables import problems_in

    em = emitter(scratch)
    em.table("t", ["Group", "Note"], [["Exposed \\mg{results.x}", "none"]])
    spec = em.document()["tables"]["t"]
    assert problems_in("t", spec, set(), Classifier.load()) == []
    table = Table("t", tuple(spec["columns"]), tuple(tuple(row) for row in spec["rows"]),
                  None, (), True, Path("r.json"))  # fmt: skip
    assert r"Exposed \textbackslash{}mg\{results.x\} & none \\" in tabular(table, "table.t")
    markdown = {**spec, "rows": [["Exposed {{results.x}}", "none"]]}
    assert [p.code for p in problems_in("t", markdown, set(), Classifier.load())] == [
        "binding-in-table"]


def test_a_latex_project_reports_nothing_of_a_latex_binding_in_an_emitted_table(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A binding in emitted table text is found in its
    Markdown form only"): in the LaTeX twin, a table emitted with a cell holding
    `\\mg{results.x}` is named by no finding of `check`; the same cell holding
    `{{results.x}}` is `binding-in-table`."""
    import shutil

    from manuscript_guard.running import run_all

    shutil.rmtree(project / "manuscript")
    shutil.copytree(Path(__file__).parent / "data" / "latex" / "manuscript",
                    project / "manuscript")  # fmt: skip
    entry = project / "manuscript" / "main.tex"
    placed = ("Table~\\ref{tab:notes} gives the notes.\n\n\\begin{table}\\caption{Notes.}"
              "\\label{tab:notes}\\mg{table.exposure_notes}\\end{table}\n\n\\section{Discussion}")
    entry.write_text(entry.read_text(encoding="utf-8").replace("\\section{Discussion}", placed),
                     encoding="utf-8")  # fmt: skip
    (project / "analysis" / "notes.py").write_text("# notes\n", encoding="utf-8")
    em = Emitter(project / "analysis" / "notes.py", root=project)
    em.table("exposure_notes", ["Group", "Note"], [["Exposed \\mg{results.x}", "none"]])
    fragment = em.write()

    def naming() -> list[tuple[str, str]]:
        report = run_all(project)[0]
        return [(f.code, f.message) for f in report.findings
                if "exposure_notes" in f.message or "results.x" in f.message]  # fmt: skip

    assert naming() == []
    fragment.write_text(fragment.read_text(encoding="utf-8").replace(
        "\\\\mg{results.x}", "{{results.x}}"), encoding="utf-8")  # fmt: skip
    from manuscript_guard.digests import write_digest

    write_digest(fragment)
    assert [code for code, _message in naming()] == ["binding-in-table"]


def test_a_p_value_typed_into_a_cell_is_not_a_threshold(scratch: Path) -> None:
    """Cells were classified with no section, so every methods_only rule applied —
    in the one place a *reported* p-value is most likely to be written."""
    em = emitter(scratch)
    em.table("t", ["Outcome", "p"], [["Hepatic", "p < 0.001"]])
    with pytest.raises(DisplayError, match="not a value this analysis emitted"):
        em.document()


# ---------------------------------------------------------------- same_as


def test_two_keys_declared_the_same_must_agree(scratch: Path) -> None:
    """G8 notices two keys while they still hold the same number, and goes quiet the moment
    they diverge — which is when it matters. Nothing recorded that they were meant to agree.
    """
    from manuscript_guard.contracts import load_results
    from manuscript_guard.gates import check_consistency

    em = emitter(scratch)
    em.value("ror.point", 0.9487, digits=2)
    em.value("ror.abstract", 3.8439, digits=2, same_as="ror.point")
    em.write()

    results, _report = load_results(scratch / "results")
    codes = {f.code for f in check_consistency(results).failures}
    assert "declared-same-but-differs" in codes


def test_two_keys_declared_the_same_and_agreeing_pass(scratch: Path) -> None:
    from manuscript_guard.contracts import load_results
    from manuscript_guard.gates import check_consistency

    em = emitter(scratch)
    em.value("ror.point", 3.8439, digits=2)
    em.value("ror.abstract", 3.8439, digits=2, same_as="ror.point")
    em.write()

    results, _report = load_results(scratch / "results")
    assert check_consistency(results).ok


def test_a_declaration_pointing_at_nothing_is_reported(scratch: Path) -> None:
    """A declaration that resolves to no key checks nothing, and looks like it checks."""
    from manuscript_guard.contracts import load_results
    from manuscript_guard.gates import check_consistency

    em = emitter(scratch)
    em.value("ror.abstract", 3.8439, digits=2, same_as="ror.typo")
    em.write()

    results, _report = load_results(scratch / "results")
    codes = {f.code for f in check_consistency(results).failures}
    assert "same-as-unresolved" in codes


def test_a_key_cannot_declare_itself(scratch: Path) -> None:
    with pytest.raises(ValueError, match="same_as itself"):
        emitter(scratch).value("ror.point", 1.0, digits=2, same_as="ror.point")


# ---------------------------------------------------------------- tables


def test_a_number_typed_into_a_cell_is_refused(scratch: Path) -> None:
    """`str(a)` in an analysis script and a hand-typed "9999" are the same thing here."""
    em = emitter(scratch)
    with pytest.raises(DisplayError, match="number written as text"):
        em.table("t", ["Group", "n"], [["Exposed", "9999"]])


def test_a_number_passed_as_a_number_is_formatted_here(scratch: Path) -> None:
    em = emitter(scratch)
    em.table("t", ["Group", "n", "%"], [["Exposed", 2018, 12.4]], digits={2: 1})
    assert em.document()["tables"]["t"]["rows"] == [["Exposed", "2018", "12.4"]]


def test_a_float_cell_must_say_how_it_rounds(scratch: Path) -> None:
    em = emitter(scratch)
    with pytest.raises(DisplayError, match="digits"):
        em.table("t", ["Group", "%"], [["Exposed", 12.4]])


def test_text_cells_are_untouched(scratch: Path) -> None:
    em = emitter(scratch)
    em.table("t", ["Characteristic", "Value"], [["Age 18-44", "n/a"], ["Grade 3", "Serious"]])
    assert em.document()["tables"]["t"]["rows"][0] == ["Age 18-44", "n/a"]


def test_a_label_containing_digits_is_not_a_claim(scratch: Path) -> None:
    """The classifier decides, exactly as it does for prose.

    "Age 18-44" and "Grade 3" are labels in a table for the same reason they are labels in
    a sentence. A rule that made an author emit `18` as a result would be answered by not
    using tables.
    """
    em = emitter(scratch)
    em.table("t", ["Characteristic", "n"], [["Age 18-44", 12], ["Grade 3", 4]])
    assert em.document()["tables"]["t"]["rows"][0][0] == "Age 18-44"


def test_a_cell_with_a_number_this_analysis_never_emitted_is_refused(scratch: Path) -> None:
    """Caught at `table()` for a bare numeral, at `document()` for one inside a phrase."""
    em = emitter(scratch)
    em.value("ror", 3.8439, digits=2)
    em.table("t", ["Outcome", "ROR"], [["Hepatic", "about 9.99"]])
    with pytest.raises(DisplayError, match="not a value this analysis emitted"):
        em.document()


def test_several_typed_numbers_in_one_cell_are_refused_even_when_all_are_emitted(
    scratch: Path,
) -> None:
    """Set membership says each number came from the analysis, not which is which.

    So `ROR 5.12 (95% CI 3.84 to 2.89)` passed with the point estimate and both bounds
    transposed — every one of them a real emitted value, in the wrong place. That is exactly
    the coincidental-match weakness this design claims not to have.
    """
    em = emitter(scratch)
    em.value("ror.point", 5.12, digits=2)
    em.value("ror.low", 3.84, digits=2)
    em.value("ror.high", 2.89, digits=2)
    em.table("t", ["Outcome", "ROR (95% CI)"], [["Hepatic", "ROR 5.12 (95% CI 3.84 to 2.89)"]])
    with pytest.raises(DisplayError, match="typed rather than composed"):
        em.document()


def test_a_composed_cell_does_not_excuse_a_copy_of_itself(scratch: Path) -> None:
    """`_composed` was a set of rendered *text*, shared across the whole emitter.

    So a stale copy-paste of group A's interval into group B's row passed the
    anti-transposition rule — identical characters, and group B's own values never used.
    Keyed by position now, which is the only thing that distinguishes the cell the emitter
    built from a cell that merely looks like it.
    """
    em = emitter(scratch)
    for key, value in (
        ("a.point", 5.12),
        ("a.low", 3.84),
        ("a.high", 8.02),
        ("b.point", 2.01),
        ("b.low", 1.05),
        ("b.high", 3.60),
    ):
        em.value(key, value, digits=2)

    em.table(
        "t",
        ["Group", "ROR (95% CI)"],
        [
            ["A", em.cell("{} (95% CI {} to {})", (5.12, 2), (3.84, 2), (8.02, 2))],
            ["B", "5.12 (95% CI 3.84 to 8.02)"],
        ],
    )
    with pytest.raises(DisplayError, match="typed rather than composed"):
        em.document()


def test_the_same_interval_composed_is_accepted(scratch: Path) -> None:
    """Identical characters; the difference is that the emitter placed each number."""
    em = emitter(scratch)
    em.value("ror.point", 3.8439, digits=2)
    em.value("ror.low", 2.1043, digits=2)
    em.value("ror.high", 7.0211, digits=2)
    em.table(
        "t",
        ["Outcome", "ROR (95% CI)"],
        [["Hepatic", em.cell("{} ({} to {})", (3.8439, 2), (2.1043, 2), (7.0211, 2))]],
    )
    assert em.document()["tables"]["t"]["rows"][0][1] == "3.84 (2.10 to 7.02)"


def test_one_emitted_number_in_a_cell_still_passes(scratch: Path) -> None:
    """A lone value has nowhere to be transposed to, so demanding em.cell() would be
    friction with nothing behind it."""
    em = emitter(scratch)
    em.value("n.cases", 77)
    em.table("t", ["Group", "n"], [["Exposed", 77]])
    assert em.document()["tables"]["t"]["rows"][0][1] == "77"


def test_a_composed_cell_is_formatted_by_the_emitter(scratch: Path) -> None:
    """An f-string and `em.cell()` produce the same characters, which is the whole problem.

    By the time `table()` sees a string it cannot tell a computed cell from a typed one, so
    the difference is made at the API: hand over the numbers, and the emitter rounds them.
    """
    em = emitter(scratch)
    em.table("t", ["Characteristic", "Exposed"], [["Female", em.cell("{} ({})", 77, (12.34, 1))]])
    assert em.document()["tables"]["t"]["rows"][0][1] == "77 (12.3)"


# ---------------------------------------------------------------- the fragment


def test_the_fragment_carries_a_digest_of_itself(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("n", 4000)
    path = em.write()
    assert read_digest(path) == sha256_of(path)


def test_the_fragment_is_written_with_lf_on_every_platform(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("n", 4000)
    assert b"\r\n" not in em.write().read_bytes()


def test_a_key_cannot_be_emitted_twice(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("n", 4000)
    with pytest.raises(ValueError, match="emitted twice"):
        em.value("n", 4001)


def test_provenance_records_the_inputs_it_read(scratch: Path) -> None:
    data = scratch / "reports.csv"
    data.write_text("a,b\n1,2\n", encoding="utf-8")
    em = Emitter(scratch / "analysis" / "run.py", inputs=[data], root=scratch)
    em.value("n", 1)
    document = json.loads(em.write().read_text(encoding="utf-8"))
    inputs = document["provenance"]["inputs"]
    assert len(inputs) == 1
    # `input_digest`, not `sha256_of`: a .csv is text, so its digest is over content rather
    # than over line endings. Asserting the raw byte digest here was asserting that a
    # declared input breaks on checkout, which is what it did. See test_input_digests.py.
    assert inputs[0]["sha256"] == input_digest(data)


def _inputs_of(em: Emitter) -> list[tuple[str, str]]:
    return [(i["path"], i["sha256"]) for i in em.document()["provenance"]["inputs"]]


def test_a_path_through_a_link_is_recorded_as_the_file_the_system_reads(scratch: Path) -> None:
    """F07 of the Known-gaps triage: `data/linked/../x.csv`, where `data/linked` is a link, was
    recorded as `data/x.csv`, collapsed as text, while Linux and macOS read the file beside
    the link's target. It is recorded as the file the system reads: there, the one beside the
    target; on Windows, which collapses ".." as text before it follows a link, `data/x.csv`.
    A ".." through no link is collapsed as before."""
    from test_review_plan import link_directory

    (scratch / "data").mkdir()
    (scratch / "data" / "x.csv").write_text("here\n1\n", encoding="utf-8")
    (scratch / "elsewhere" / "inner").mkdir(parents=True)
    (scratch / "elsewhere" / "x.csv").write_text("beside the target\n2\n", encoding="utf-8")
    link_directory(scratch / "data" / "linked", scratch / "elsewhere" / "inner")
    em = emitter(scratch)
    em.add_input("data/linked/../x.csv")
    em.add_input("analysis/../data/x.csv")
    here = ("data/x.csv", input_digest(scratch / "data" / "x.csv"))
    beside = ("elsewhere/x.csv", input_digest(scratch / "elsewhere" / "x.csv"))
    assert _inputs_of(em) == ([here] if os.name == "nt" else [beside, here])


def test_a_link_after_the_last_dotdot_is_not_followed(scratch: Path) -> None:
    """F07 of the Known-gaps triage: only the names up to the last ".." are resolved, as the
    system resolves them; a file that is itself a link, as a git-annex input is, keeps its own
    name after one."""
    (scratch / "data").mkdir()
    (scratch / "store").mkdir()
    (scratch / "store" / "object").write_text("a\n1\n", encoding="utf-8")
    try:
        (scratch / "data" / "x.csv").symlink_to(scratch / "store" / "object")
    except (OSError, NotImplementedError):
        pytest.skip("this system makes no symbolic links")
    em = emitter(scratch)
    em.add_input("analysis/../data/x.csv")
    assert [path for path, _digest in _inputs_of(em)] == ["data/x.csv"]


def test_a_tilde_before_a_name_is_a_folder_of_the_project(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F07 of the Known-gaps triage: Python expanded `~name` as well as `~`, so an input in a
    project folder named `~raw` was read from beside the user's folder, where R reads it in
    the project. Both expand `~` alone or before a separator, and `~raw/x.csv` is the
    project's; `~/x.csv` is still in the home folder."""
    home = scratch.parent / "users" / "me"
    (home.parent / "raw").mkdir(parents=True)
    home.mkdir()
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("USERNAME", "me")
    (home.parent / "raw" / "x.csv").write_text("beside the user's folder\n", encoding="utf-8")
    (home / "x.csv").write_text("in the user's folder\n", encoding="utf-8")
    (scratch / "~raw").mkdir()
    (scratch / "~raw" / "x.csv").write_text("in the project\n", encoding="utf-8")
    em = emitter(scratch)
    em.add_input("~raw/x.csv")
    em.add_input("~/x.csv")
    [project, homed] = _inputs_of(em)
    assert project == ("~raw/x.csv", input_digest(scratch / "~raw" / "x.csv"))
    assert homed[1] == input_digest(home / "x.csv")


def test_one_file_spelt_in_two_cases_is_one_input_in_the_disk_s_case(scratch: Path) -> None:
    """F07 of the Known-gaps triage: on Windows a path was recorded in the case it was written
    in, so one file spelt in two cases was two inputs, and the path in another case than the
    disk's named no file in a clone on Linux. Where the system ignores case, each name is
    recorded as its folder lists it, whichever spelling comes first."""
    (scratch / "data" / "sub").mkdir(parents=True)
    (scratch / "data" / "sub" / "x.csv").write_text("a\n1\n", encoding="utf-8")
    if not (scratch / "DATA" / "SUB" / "X.csv").exists():
        pytest.skip("a file system that tells case apart")
    em = emitter(scratch)
    for spelt in ("DATA/Sub/X.CSV", "data/sub/x.csv", "data/./SUB/x.csv"):
        em.add_input(spelt)
    assert _inputs_of(em) == [("data/sub/x.csv", input_digest(scratch / "data/sub/x.csv"))]


def _from_another_folder(scratch: Path, here: str | None) -> Path:
    """The project with `data/tiny.csv` at its root, and in `analysis/`, where the analysis
    runs, `here`: no `data/` (None), another file of that name ("other"), the root's `data/`
    through a link ("link"), or that file alone, the root holding none ("alone")."""
    from test_review_plan import link_directory

    (scratch / "data").mkdir()
    (scratch / "data" / "tiny.csv").write_text("a\n1\n", encoding="utf-8")
    if here == "link":
        link_directory(scratch / "analysis" / "data", scratch / "data")
    elif here is not None:
        (scratch / "analysis" / "data").mkdir()
        (scratch / "analysis" / "data" / "tiny.csv").write_text("a\n2\n", encoding="utf-8")
        if here == "alone":
            (scratch / "data" / "tiny.csv").unlink()
    return scratch / "analysis"


@pytest.mark.parametrize(
    ("ran_in", "here", "refused"),
    [("root", None, False), ("analysis", None, False), ("analysis", "link", False),
     ("analysis", "other", True), ("analysis", "alone", True), ("root", "other", False)],
    ids=["from the root", "from a folder without one", "the same file through a link",
         "another file", "the only file", "from the root beside another"],
)  # fmt: skip
@pytest.mark.parametrize("declared", ["add_input", "inputs", "dataset", "dictionary"])
def test_a_relative_input_is_read_from_the_root_and_another_where_it_runs_is_refused(
    scratch: Path, monkeypatch: pytest.MonkeyPatch, ran_in: str, here: str | None,
    refused: bool, declared: str,
) -> None:
    """F07 of the Known-gaps triage (Basile, 2026-12-14): both emitters read a relative input
    from the project root. Where the folder the analysis runs in holds another file under
    that name, which the script's own reader opened, or the only one, the emitter stops and
    names both rather than record the root's; the same file reached through a link is no
    other. Whether it is declared with `add_input`, given to the emitter, named by a dataset
    or a dictionary's release file."""
    folder = _from_another_folder(scratch, here)
    monkeypatch.chdir(scratch if ran_in == "root" else folder)

    def declare() -> Emitter:
        if declared == "inputs":
            return Emitter(scratch / "analysis" / "run.py", root=scratch,
                           inputs=["data/tiny.csv"])  # fmt: skip
        em = emitter(scratch)
        if declared == "add_input":
            em.add_input("data/tiny.csv")
        elif declared == "dataset":
            data = scratch / "data" / "tiny.csv"
            em.dataset("tiny", "data/tiny.csv", extracted="2024-03-01",
                       fingerprint=sha256_of(data)[:16] if data.exists() else "0" * 16)
        else:
            em.dictionary("Terms", "1.0", release_file="data/tiny.csv")
        return em

    if refused:
        with pytest.raises(ValueError) as raised:
            declare()
        said = str(raised.value).replace("\\", "/")
        assert "data/tiny.csv" in said and "analysis/data/tiny.csv" in said
        return
    em = declare()
    em.value("n", 1)
    assert _inputs_of(em) == [("data/tiny.csv", input_digest(scratch / "data" / "tiny.csv"))]


# ------------------------------------------------- what an ordinary clinical table needs


def write(em: Emitter) -> None:
    em.write("results/probe.json")


def test_n_over_N_can_be_emitted(scratch: Path) -> None:
    """The commonest cell format in medicine, and it could not be written at all.

    `em.cell("{}/{}", 77, 412)` renders `77/412`, which the tokenizer reads as one atom -
    neither "77" nor "412" - so the composed cell was rejected as a number the analysis
    never produced. A cell the emitter composed is now checked on its template instead.
    """
    em = emitter(scratch)
    em.table("t", ["Group", "n/N"], [["Exposed", em.cell("{}/{}", 77, 412)]])
    write(em)


def test_a_p_value_too_small_to_state_goes_in_a_table(scratch: Path) -> None:
    em = emitter(scratch)
    em.table("t", ["Group", "p"], [["Exposed", em.cell("{}", (3.2e-7, "<0.001"))]])
    write(em)


def test_a_comparator_display_must_be_true_of_its_value(scratch: Path) -> None:
    """The display is checked against the number, so it cannot invent a significance."""
    em = emitter(scratch)
    with pytest.raises(DisplayError, match="below 0.001, but it is 0.4"):
        em.table("t", ["Group", "p"], [["Exposed", em.cell("{}", (0.4, "<0.001"))]])


def test_a_header_can_carry_a_computed_count(scratch: Path) -> None:
    """"Exposed (n = 412)" is where a group size is written, and headers were `list[str]`.

    The only way to put the count there was to type it, which the header check then refused
    - so an ordinary table header could not be written. Passing a `Composed` failed with
    "'Composed' object is not iterable" three frames away.
    """
    em = emitter(scratch)
    em.table("t", ["Group", em.cell("Exposed (n = {})", 412)], [["a", "b"]])
    write(em)


def test_a_typed_count_in_a_header_is_still_refused(scratch: Path) -> None:
    em = emitter(scratch)
    em.table("t", ["Group", "Exposed (n = 412)"], [["a", "b"]])
    with pytest.raises(DisplayError, match="'412' in 'Exposed"):
        write(em)


def test_a_count_typed_into_a_template_is_refused(scratch: Path) -> None:
    """The exemption covers what the emitter formatted, not what the script typed round it."""
    em = emitter(scratch)
    em.table("t", ["Group", "x"], [["Exposed", em.cell("{} (n = 412)", 77)]])
    with pytest.raises(DisplayError, match="'412'"):
        write(em)


def test_a_convention_in_a_template_is_allowed(scratch: Path) -> None:
    """"95% CI" is a conventional level, so the template that carries it passes."""
    em = emitter(scratch)
    em.table(
        "t",
        ["Group", "ROR"],
        [["Exposed", em.cell("{} (95% CI {} to {})", (3.84, 2), (2.10, 2), (7.02, 2))]],
    )
    write(em)


def test_a_transposed_interval_is_still_caught_in_a_typed_cell(scratch: Path) -> None:
    """The guarantee the composed-cell exemption must not weaken."""
    em = emitter(scratch)
    em.value("ror.point", 3.84, digits=2)
    em.value("ror.low", 2.10, digits=2)
    em.value("ror.high", 7.02, digits=2)
    em.table("t", ["Group", "ROR"], [["Exposed", "3.84 (7.02 to 2.10)"]])
    with pytest.raises(DisplayError, match="typed rather than composed"):
        write(em)


# ---------------------------------------------------------- RECORD 6.1 code lists


def test_a_code_list_table_can_be_emitted(scratch: Path) -> None:
    """RECORD 6.1 requires the code lists to be published, and this toolkit forbade it.

    A cell reading "10019663, 10019708" was refused as "a number written as text", and even
    one code per row the numeric codes would not classify: the system that names them is in
    the next column and the check reads one cell at a time. A reporting guideline the
    toolkit ships could not be complied with using the toolkit.
    """
    em = emitter(scratch)
    em.code_list(
        "outcome_codes",
        [
            {"concept": "Hepatic injury", "system": "ICD-10", "codes": ["K71.0", "K71.9"]},
            {"concept": "Hepatic injury", "system": "MedDRA PT", "codes": ["10019663"]},
        ],
        caption="Code lists used to identify the outcome (RECORD 6.1).",
    )
    document = em.document()
    assert document["tables"]["outcome_codes"]["rows"][0][2] == "K71.0, K71.9"
    assert document["code_lists"]["outcome_codes"][1]["codes"] == ["10019663"]
    write(em)


def test_a_code_list_keeps_the_codes_as_data(scratch: Path) -> None:
    """The rendered cell is for the reader; the list is for the next check and the next study."""
    em = emitter(scratch)
    em.code_list("c", [{"concept": "x", "system": "ICD-10", "codes": ["K71.0", "K71.1"]}])
    assert em.document()["code_lists"]["c"] == [
        {"concept": "x", "system": "ICD-10", "codes": ["K71.0", "K71.1"]}
    ]


def test_a_code_list_entry_must_be_complete(scratch: Path) -> None:
    em = emitter(scratch)
    with pytest.raises(DisplayError, match="missing codes"):
        em.code_list("c", [{"concept": "x", "system": "ICD-10"}])


def test_an_empty_code_list_is_refused(scratch: Path) -> None:
    """A concept that matched nothing is a finding, not a formatting choice."""
    em = emitter(scratch)
    with pytest.raises(DisplayError, match="no codes"):
        em.code_list("c", [{"concept": "x", "system": "ICD-10", "codes": []}])


def test_a_typed_numeric_code_list_is_still_refused(scratch: Path) -> None:
    """The exemption belongs to the emitter's own join, not to any string of codes.

    Only numeric codes are caught this way. A typed list of ICD-10 codes passes, because
    `K71.0` classifies as an identifier wherever it appears and nothing that begins with a
    letter is a measurement — `code_list()` earns its place by keeping the list as data the
    analysis can select on, not by being the only way to print one.
    """
    em = emitter(scratch)
    with pytest.raises(DisplayError, match="number written as text"):
        em.table("c", ["Concept", "System", "Codes"], [["x", "MedDRA", "10019663 10019708"]])


def test_an_interval_publishes_three_keys_with_their_roles(scratch: Path) -> None:
    em = emitter(scratch)
    em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)
    values = em.document()["values"]
    assert values["ror.point"]["display"] == "3.84"
    assert values["ror.ci_low"]["bounds"] == "ror.point"
    assert values["ror.ci_low"]["bound"] == "low"
    assert values["ror.ci_high"]["bound"] == "high"


def test_an_interval_must_bracket_its_estimate(scratch: Path) -> None:
    with pytest.raises(DisplayError, match="does not bracket"):
        emitter(scratch).interval("ror", 3.84, 7.02, 2.10, digits=2)


# ------------------------------------------------ a second interval on one estimate


def test_a_second_interval_is_named_by_its_level(scratch: Path) -> None:
    """A 90% CI beside the 95% is ordinary in a disproportionality paper, and was
    inexpressible: `interval()` wrote one fixed pair of key names, and declaring a second
    pair by hand is now refused as a duplicated bound."""
    em = emitter(scratch)
    em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)
    em.interval("ror", low=2.5104, high=5.8722, level="90%", digits=2)
    values = em.document()["values"]
    assert values["ror.ci90_low"]["display"] == "2.51"
    assert values["ror.ci90_low"]["bounds"] == "ror.point"
    assert values["ror.ci90_low"]["level"] == "90%"
    assert values["ror.ci_low"]["display"] == "2.10", "the first interval is untouched"
    assert "level" not in values["ror.ci_low"]


def test_a_second_interval_does_not_republish_the_estimate(scratch: Path) -> None:
    """Two keys holding one number is the thing G8 exists to watch; `same_as` is the way to
    say it deliberately. So omitting `point` reuses the estimate rather than copying it."""
    em = emitter(scratch)
    em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)
    em.interval("ror", low=2.5104, high=5.8722, level="90%", digits=2)
    assert sorted(em.document()["values"]) == [
        "ror.ci90_high",
        "ror.ci90_low",
        "ror.ci_high",
        "ror.ci_low",
        "ror.point",
    ]


def test_a_second_interval_must_bracket_the_estimate_it_reuses(scratch: Path) -> None:
    em = emitter(scratch)
    em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)
    with pytest.raises(DisplayError, match="does not bracket"):
        em.interval("ror", low=4.10, high=5.87, level="90%", digits=2)


def test_a_level_without_an_estimate_to_attach_to_is_refused(scratch: Path) -> None:
    """Rather than inventing `ror.point` from the bounds, which is a computed estimate the
    analysis never produced."""
    with pytest.raises(DisplayError, match="has not been emitted"):
        emitter(scratch).interval("ror", low=2.51, high=5.87, level="90%", digits=2)


def test_an_interval_needs_both_ends(scratch: Path) -> None:
    with pytest.raises(DisplayError, match="both `low` and `high`"):
        emitter(scratch).interval("ror", 3.84, low=2.10, digits=2)


@pytest.mark.parametrize(
    ("level", "key"),
    [
        ("90%", "ror.ci90_low"),
        ("95% CrI", "ror.ci95cri_low"),
        ("one-sided 97.5", "ror.cionesided975_low"),
    ],
)
def test_a_level_names_the_key_the_same_way_every_time(scratch: Path, level, key) -> None:
    """Derived rather than asked for, so a reader of the manuscript source can tell which
    interval a binding is without opening the results file — and so two analyses quoting a
    90% CI produce the same key."""
    em = emitter(scratch)
    em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)
    em.interval("ror", low=2.5104, high=5.8722, level=level, digits=2)
    assert key in em.document()["values"]


def test_a_level_that_names_no_key_is_refused(scratch: Path) -> None:
    em = emitter(scratch)
    em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)
    with pytest.raises(DisplayError, match="no letters or digits"):
        em.interval("ror", low=2.51, high=5.87, level="—", digits=2)


def test_a_level_on_something_that_bounds_nothing_is_refused(scratch: Path) -> None:
    """`level` alone says which interval a bound belongs to, and a value that bounds nothing
    has no interval to belong to. Accepting it would put a field in the fragment that no
    gate reads, which is how a declaration comes to look like a check."""
    with pytest.raises(ValueError, match="without being a bound"):
        emitter(scratch).value("ror.point", 3.84, digits=2, level="90%")


def test_a_code_list_cell_must_match_its_published_list(scratch: Path) -> None:
    """The abuse of the code-list exemption, which had no test until the inventory asked.

    A code-list cell is exempt from the emitted-value check because it is a join of the
    codes published beside it. Nothing about that is self-evident from the cell, so the
    fragment is what it is checked against - and a cell claiming to be a code list while
    saying something else must be refused.
    """
    import copy

    em = emitter(scratch)
    em.code_list("codes", [{"concept": "x", "system": "ICD-10", "codes": ["K71.0"]}])
    document = em.document()
    published = copy.deepcopy(document["code_lists"])
    # The emitter's own output, then the claim falsified: the cell says something the
    # published list does not.
    document["tables"]["codes"]["rows"][0][2] = "K71.0, and 4281003.55 besides"

    from manuscript_guard.classify import Classifier
    from manuscript_guard.tables import problems_in

    problems = problems_in(
        "codes",
        document["tables"]["codes"],
        set(),
        Classifier.load(),
        document.get("code_lists"),
    )
    assert any(p.code == "code-list-does-not-match" for p in problems), [p.code for p in problems]
    # Checking must not rewrite what it is checking against: a validator that cleared the
    # published codes would make every later cell agree with an empty list.
    assert document["code_lists"] == published


# ------------------------------------------------ a number too small to write as a decimal


def test_a_rounding_that_destroys_the_number_is_refused(scratch: Path) -> None:
    """`digits=2` on a p-value of 3.2e-9 published "0.00".

    The emitter printing a number that is not the number, silently, in the field a reader
    looks at first. An explicit `display` has been checked against its value since round two;
    a *derived* display was checked against nothing at all.
    """
    with pytest.raises(DisplayError, match="which is not this number"):
        emitter(scratch).value("p", 3.2e-9, digits=2)


def test_a_value_that_really_is_zero_still_rounds(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("d", 0.0, digits=2)
    assert em.document()["values"]["d"]["display"] == "0.00"


def test_a_small_negative_is_refused_too(scratch: Path) -> None:
    """"-0.00" is the same failure wearing a sign."""
    with pytest.raises(DisplayError, match="which is not this number"):
        emitter(scratch).value("d", -1e-9, digits=2)


@pytest.mark.parametrize(
    "display",
    ["3.2 × 10⁻⁹", "3.2 x 10-9", "3.2 × 10^-9", "3.2e-9", "3.2E-9", "3.2*10**-9"],
)
def test_scientific_notation_is_a_rendering_a_journal_prints(scratch: Path, display) -> None:
    """The way out of the case above, in the notation a paper is actually written in.

    Only `3.2e-9` parsed before, so an author who wanted the number stated precisely had to
    print it the way a programmer types it — and the alternative they reach for instead is
    `digits=`, which rounds it to nothing.
    """
    em = emitter(scratch)
    em.value(f"p{abs(hash(display)) % 9999}", 3.2e-9, display=display)


def test_scientific_notation_is_still_checked_against_its_value(scratch: Path) -> None:
    """Accepting the notation must not mean accepting whatever is written in it."""
    with pytest.raises(DisplayError, match="reads as"):
        emitter(scratch).value("p", 3.2e-9, display="3.2 × 10⁻⁸")


def test_a_superscript_exponent_is_not_read_as_a_unit(scratch: Path) -> None:
    """Before, "10⁻⁹" could only parse as the *unit* of 3.2 — which would have made
    "3.2 × 10⁻⁹" a valid display for a value of 3.2."""
    with pytest.raises(DisplayError):
        emitter(scratch).value("p", 3.2, display="3.2 × 10⁻⁹")


def test_the_tolerance_follows_the_exponent(scratch: Path) -> None:
    """Half a unit in the last place *shown*. From the mantissa alone the tolerance is a
    fixed ~0.005 however small the number is, and every display below 1e-3 passes."""
    em = emitter(scratch)
    em.value("ok", 1.2e-6, display="1.2 × 10⁻⁶")
    with pytest.raises(DisplayError, match="reads as"):
        em.value("bad", 1.2e-6, display="9.99 × 10⁻⁶")


# ---------------------------------------------------------------- parameters and software


def _run(scratch: Path, body: str) -> dict:
    """Run `body` as the project's analysis script and return the values it wrote."""
    import runpy

    script = scratch / "analysis" / "run.py"
    script.write_text(
        "from statistics import NormalDist\n"
        "from manuscript_guard.emit import Emitter\n"
        "em = Emitter(__file__)\n" + body + "em.write()\n",
        encoding="utf-8",
    )
    runpy.run_path(str(script), run_name="__main__")
    return json.loads((scratch / "results" / "run.json").read_text(encoding="utf-8"))["values"]


def test_a_parameter_is_handed_back_and_published_as_typed(scratch: Path) -> None:
    """The value the Methods quote is the value the code ran with, and a threshold is not
    rounded: 0.025 at two places is 0.03, a different test."""
    values = _run(
        scratch,
        'alpha = em.parameter("alpha", 0.025)\n'
        "z = NormalDist().inv_cdf(1 - alpha / 2)\n"
        'em.value("z", z, digits=2)\n',
    )
    assert values["param.alpha"] == {
        "value": 0.025, "display": "0.025", "role": "parameter", "read": True,
    }  # fmt: skip
    assert values["z"]["display"] == "2.24"


def test_a_parameter_still_rounds_when_asked(scratch: Path) -> None:
    em = emitter(scratch)
    assert em.parameter("ratio", 1 / 3, digits=2) == 1 / 3
    assert em.document()["values"]["param.ratio"]["display"] == "0.33"


@pytest.mark.parametrize(
    "body",
    [
        # Declared and thrown away.
        'em.parameter("signal.min_cases", 3)\n',
        # Declared, named, and the name never read: the example's signal criterion, stated
        # in the Methods and applied nowhere.
        'min_cases = em.parameter("signal.min_cases", 3)\n',
        # Read in another function, where the same name is somebody else's.
        'def f():\n    min_cases = em.parameter("signal.min_cases", 3)\n'
        "def g(min_cases=0):\n    return 1\n"
        "f()\n",
        # A local name, in a function that declares another one global.
        "def f():\n    global other\n    other = 1\n"
        '    min_cases = em.parameter("signal.min_cases", 3)\n'
        "f()\n",
        # A local name, where a function inside declares its own of that spelling global.
        'def f():\n    min_cases = em.parameter("signal.min_cases", 3)\n'
        "    def g():\n        global min_cases\n"
        "f()\n",
    ],
)
def test_a_parameter_declared_and_never_read_says_so(scratch: Path, body: str) -> None:
    assert _run(scratch, body)["param.signal.min_cases"]["read"] is False


@pytest.mark.parametrize(
    "body",
    [
        'min_cases = em.parameter("signal.min_cases", 3)\nsignal = 5 >= min_cases\n',
        'signal = 5 >= em.parameter("signal.min_cases", 3)\n',
        'def f():\n    min_cases = em.parameter("signal.min_cases", 3)\n    return min_cases\n'
        "f()\n",
        'if (min_cases := em.parameter("signal.min_cases", 3)) > 0:\n    pass\n',
        # Named at the top of the script, and read inside a function.
        'min_cases = em.parameter("signal.min_cases", 3)\n'
        "def f():\n    return 5 >= min_cases\n"
        "f()\n",
        # Named in a method, which is a function like any other.
        "class Rule:\n    def applies(self):\n"
        '        min_cases = em.parameter("signal.min_cases", 3)\n'
        "        return 5 >= min_cases\n"
        "Rule().applies()\n",
        'signal = max(em.parameter("signal.min_cases", 3), 1)\n',
    ],
)
def test_a_parameter_read_again_says_so(scratch: Path, body: str) -> None:
    assert _run(scratch, body)["param.signal.min_cases"]["read"] is True


@pytest.mark.parametrize(
    "body",
    [
        "class Settings:\n    pass\n"
        "settings = Settings()\n"
        'settings.min_cases = em.parameter("signal.min_cases", 3)\n',
        # Kept on a class, and read from outside it as the class's attribute. The name was
        # looked for in the whole script, where nothing reads it as a name.
        'class Settings:\n    MIN_CASES = em.parameter("signal.min_cases", 3)\n'
        "signal = 5 >= Settings.MIN_CASES\n",
        # Assigned as a global by a function, and read outside it.
        "def setup():\n    global min_cases\n"
        '    min_cases = em.parameter("signal.min_cases", 3)\n'
        "setup()\nsignal = 5 >= min_cases\n",
        "def outer():\n    min_cases = 0\n"
        "    def inner():\n        nonlocal min_cases\n"
        '        min_cases = em.parameter("signal.min_cases", 3)\n'
        "    inner()\n    return 5 >= min_cases\n"
        "outer()\n",
        # Into a tuple, a list, a set or a dictionary written round the call.
        'alpha, min_cases = 0.05, em.parameter("signal.min_cases", 3)\n',
        'levels = [em.parameter("signal.min_cases", 3)]\n',
        'levels = {em.parameter("signal.min_cases", 3)}\n',
        'levels = {"min_cases": em.parameter("signal.min_cases", 3)}\n',
    ],
)
def test_where_a_parameter_goes_unfollowed_nothing_is_claimed(scratch: Path, body: str) -> None:
    """An attribute, a class's own name, a name of another scope and a tuple are places the
    reading does not follow, so it records nothing rather than a guess either way."""
    assert "read" not in _run(scratch, body)["param.signal.min_cases"]


def test_two_parameters_declared_on_one_line_into_a_tuple_claim_nothing(scratch: Path) -> None:
    """`a, b = em.parameter(...), em.parameter(...)` was recorded as read for both, since
    each call sits inside the tuple, and neither name need be read."""
    values = _run(scratch, 'a, b = em.parameter("a", 1), em.parameter("b", 2)\n')
    assert "read" not in values["param.a"] and "read" not in values["param.b"]


def _run_beside_settings(
    scratch: Path, monkeypatch: pytest.MonkeyPatch, settings: str, body: str
) -> dict:
    """Run `body` as the project's analysis script beside a module `settings.py` it imports,
    which holds `settings` and declares on the script's emitter, and return the values."""
    import runpy
    import sys

    analysis = scratch / "analysis"
    (analysis / "shared.py").write_text("em = None\n", encoding="utf-8")
    (analysis / "settings.py").write_text("from shared import em\n" + settings, encoding="utf-8")
    (analysis / "run.py").write_text(
        "import shared\n"
        "from manuscript_guard.emit import Emitter\n"
        "em = shared.em = Emitter(__file__)\n"
        "import settings\n" + body + "em.write()\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(analysis))
    try:
        runpy.run_path(str(analysis / "run.py"), run_name="__main__")
    finally:
        for module in ("shared", "settings"):
            sys.modules.pop(module, None)
    return json.loads((scratch / "results" / "run.json").read_text(encoding="utf-8"))["values"]


@pytest.mark.parametrize(
    "body",
    [
        "signal = 5 >= settings.MIN_CASES\n",
        "from settings import MIN_CASES\nsignal = 5 >= MIN_CASES\n",
    ],
)
def test_a_name_at_the_top_of_a_module_the_script_imports_claims_nothing(
    scratch: Path, monkeypatch: pytest.MonkeyPatch, body: str
) -> None:
    """Other files read a module's names as its attributes, which the reading of the module
    does not follow. Looked for in the module alone, a threshold kept in a shared
    `settings.py` and applied by the script was recorded as never read, and failed."""
    declared = 'MIN_CASES = em.parameter("signal.min_cases", 3)\n'
    values = _run_beside_settings(scratch, monkeypatch, declared, body)
    assert "read" not in values["param.signal.min_cases"]


@pytest.mark.parametrize(
    ("settings", "body", "read"),
    [
        # In the script the emitter was given, which nothing imports: unread, as before.
        ("", 'MIN_CASES = em.parameter("signal.min_cases", 3)\n', False),
        # In a function of the module, where the name is the function's own.
        (
            'def declare():\n    min_cases = em.parameter("signal.min_cases", 3)\n',
            "settings.declare()\n",
            False,
        ),
        (
            'def declare():\n    min_cases = em.parameter("signal.min_cases", 3)\n'
            "    return min_cases\n",
            "signal = 5 >= settings.declare()\n",
            True,
        ),
        # Thrown away at the top of the module: no name is assigned for anything to read.
        ('em.parameter("signal.min_cases", 3)\n', "", False),
    ],
)
def test_a_module_the_script_imports_is_judged_where_a_name_is_its_own(
    scratch: Path, monkeypatch: pytest.MonkeyPatch, settings: str, body: str, read: bool
) -> None:
    values = _run_beside_settings(scratch, monkeypatch, settings, body)
    assert values["param.signal.min_cases"]["read"] is read


@pytest.mark.parametrize("key", ["Alpha", "alpha level", "alpha-level", ".alpha", "alpha."])
def test_a_parameter_key_the_methods_cannot_bind_is_refused(scratch: Path, key: str) -> None:
    with pytest.raises(ValueError, match="lowercase letters"):
        emitter(scratch).parameter(key, 0.05)


def test_a_parameter_is_one_key_like_any_value(scratch: Path) -> None:
    em = emitter(scratch)
    em.parameter("alpha", 0.05)
    with pytest.raises(ValueError, match="emitted twice"):
        em.parameter("alpha", 0.01)


def test_software_is_the_version_the_run_imported(scratch: Path) -> None:
    import importlib.metadata
    import platform

    import yaml  # noqa: F401 - imported so that the run has used it

    em = emitter(scratch)
    assert em.software("python") == platform.python_version()
    assert em.software("PyYAML") == importlib.metadata.version("PyYAML")
    values = em.document()["values"]
    assert values["software.pyyaml"]["role"] == "software"
    assert values["software.pyyaml"]["label"] is True
    assert values["software.python"]["display"] == platform.python_version()


def test_software_is_found_imported_without_a_top_level_txt(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Python 3.10 maps modules to distributions through `top_level.txt` alone, and a wheel
    built without one maps to nothing: statsmodels 0.15 was refused there in a run that had
    imported it. The distribution's list of files names its modules either way."""
    import importlib.metadata

    import hypothesis  # noqa: F401 - imported so that the run has used it

    monkeypatch.setattr(importlib.metadata, "packages_distributions", lambda: {})
    assert emitter(scratch).software("hypothesis") == importlib.metadata.version("hypothesis")


def test_software_the_run_imported_is_found_from_its_own_distribution(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`packages_distributions` reads every installed distribution, and where several hundred
    are installed that was seconds of each script that recorded a version. The named
    distribution says what it provides, and the others are read only before a refusal."""
    import importlib.metadata

    import hypothesis  # noqa: F401 - imported so that the run has used it
    import yaml  # noqa: F401

    def every_distribution() -> dict:
        raise AssertionError("every installed distribution was read")

    monkeypatch.setattr(importlib.metadata, "packages_distributions", every_distribution)
    em = emitter(scratch)
    assert em.software("PyYAML") == importlib.metadata.version("PyYAML")
    assert em.software("hypothesis") == importlib.metadata.version("hypothesis")


def test_software_whose_own_distribution_names_no_module_is_looked_up_among_all(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A distribution that lists no files and declares no module, under a name that is not
    its module's, is still found through the table of every distribution."""
    import importlib.metadata

    import yaml  # noqa: F401 - imported so that the run has used it

    installed = importlib.metadata.distribution

    class Silent:
        files = None

        def __init__(self, name: str) -> None:
            self._installed = installed(name)

        def read_text(self, filename: str) -> str | None:
            return None if filename == "top_level.txt" else self._installed.read_text(filename)

        def __getattr__(self, attribute: str) -> object:
            return getattr(self._installed, attribute)

    monkeypatch.setattr(importlib.metadata, "distribution", Silent)
    monkeypatch.setattr(importlib.metadata, "packages_distributions", lambda: {"yaml": ["PyYAML"]})
    assert emitter(scratch).software("PyYAML") == installed("PyYAML").version


def test_software_named_with_an_underscore_for_its_hyphen_is_found_imported(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The version lookup reads `python_dateutil` as `python-dateutil`. Its modules were then
    looked up under the name as spelt, so where the distribution lists no files, as one a
    system package manager installed may not, the run was refused as never having imported
    what it had."""
    import importlib.metadata

    pytest.importorskip("dateutil")
    installed = importlib.metadata.distribution

    class Unlisted:
        files = None

        def __init__(self, name: str) -> None:
            self._installed = installed(name)

        def __getattr__(self, attribute: str) -> object:
            return getattr(self._installed, attribute)

    monkeypatch.setattr(importlib.metadata, "distribution", Unlisted)
    version = installed("python-dateutil").version
    assert emitter(scratch).software("python_dateutil") == version


def test_software_installed_and_never_imported_is_refused(scratch: Path) -> None:
    """The Methods would name software that computed nothing."""
    import sys

    saved = {
        name: sys.modules.pop(name)
        for name in list(sys.modules)
        if name == "pip" or name.startswith("pip.")
    }
    try:
        with pytest.raises(ValueError, match="has not imported it"):
            emitter(scratch).software("pip")
    finally:
        sys.modules.update(saved)


def test_software_that_is_not_installed_is_refused(scratch: Path) -> None:
    with pytest.raises(ValueError, match="no installed distribution"):
        emitter(scratch).software("no-such-distribution-anywhere")


def _software_from_two_scripts(scratch: Path, monkeypatch: pytest.MonkeyPatch,
                               second_version: str | None = None) -> tuple:  # fmt: skip
    """`software.python` recorded by `run.py` and then by `other.py`, the second under
    `second_version` where one is given, and the results as `check` reads them."""
    import platform

    from manuscript_guard.contracts.results import load_results

    (scratch / "analysis" / "other.py").write_text("# other\n", encoding="utf-8")
    first = emitter(scratch)
    first.software("python")
    first.write()
    if second_version is not None:
        monkeypatch.setattr(platform, "python_version", lambda: second_version)
    second = Emitter(scratch / "analysis" / "other.py", root=scratch)
    second.software("python")
    second.write()
    return load_results(scratch / "results")


def test_one_version_two_scripts_record_is_one_record(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every script that ran R may say which R it ran: on the bisphosphonates paper two
    scripts recording `software.r`, the same version, was reported as a key defined twice.
    One version is one record, kept by the first fragment."""
    import platform

    results, report = _software_from_two_scripts(scratch, monkeypatch)
    assert "duplicate-key" not in {f.code for f in report.findings}, report.findings
    software = results.values["software.python"]
    assert software.display == platform.python_version()
    assert software.source.name == "other.json", "the first fragment, as `check` reads them"
    # The other fragments that declare it, for a package that holds one and not the first.
    assert [path.name for path in results.shared["software.python"]] == ["run.json"]


def test_two_versions_two_scripts_record_are_a_key_defined_twice(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two scripts run under two versions of one piece of software: the Methods can name only
    one, so it is still `duplicate-key`, and the message says which version each recorded."""
    import platform

    _results, report = _software_from_two_scripts(scratch, monkeypatch, "2.7.0")
    found = [f for f in report.findings if f.code == "duplicate-key"]
    assert len(found) == 1, report.findings
    said = f"{found[0].message} {found[0].context}"
    assert platform.python_version() in said and "2.7.0" in said
    assert "other.json" in said and "run.json" in said


def test_an_interval_records_the_level_the_script_states_once(scratch: Path) -> None:
    """Item 33: `level` names a second interval's keys, so the first one's level is said on
    the emitter, and recorded on its bounds without renaming them."""
    em = Emitter(scratch / "analysis" / "run.py", root=scratch, ci_level="95%")
    em.interval("ror", 3.8, 2.1, 7.0, digits=2)
    em.interval("ror", low=2.5, high=5.9, level="90%", digits=2)
    values = em.document()["values"]
    assert values["ror.ci_low"]["level"] == values["ror.ci_high"]["level"] == "95%"
    assert values["ror.ci90_low"]["level"] == "90%"
    plain = emitter(scratch)
    plain.interval("hr", 1.5, 1.1, 2.0, digits=2)
    assert "level" not in plain.document()["values"]["hr.ci_low"]
    with pytest.raises(ValueError, match="a level is a percentage"):
        Emitter(scratch / "analysis" / "run.py", root=scratch, ci_level="95")


def test_a_spread_says_which_it_is(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("age.mean", 45.2, digits=1)
    em.value("age.sd", 12.3, digits=1, spread="sd", of="age.mean")
    assert em.document()["values"]["age.sd"] == {
        "value": 12.3, "display": "12.3", "digits": 1, "of": "age.mean", "spread": "sd",
    }  # fmt: skip
    with pytest.raises(ValueError, match="spread is one of sd, se"):
        em.value("age.iqr", 3.0, digits=1, spread="iqr")
    with pytest.raises(ValueError, match="with `of` alone"):
        em.value("age.se", 1.0, digits=1, spread="se", of="age.mean", over="cohort.n")


def test_a_mean_names_its_variable_and_the_reason_its_skew_is_let_stand(scratch: Path) -> None:
    """`variable` names the data dictionary's entry a mean is of, which G15 reads its floor
    from; `skewed_ok` is a sentence, said of a mean that names its variable."""
    em = emitter(scratch)
    em.value("crp.mean", 5.1, digits=1, variable="crp", skewed_ok="as the trial registered it")
    em.value("los.mean", 6, variable="los")
    assert em.document()["values"]["crp.mean"] == {
        "value": 5.1, "display": "5.1", "digits": 1, "variable": "crp",
        "skewed_ok": "as the trial registered it",
    }  # fmt: skip
    assert em.document()["values"]["los.mean"] == {"value": 6, "display": "6", "variable": "los"}
    refused = [
        ({"variable": ""}, "variable names an entry"),
        ({"variable": "  "}, "variable names an entry"),
        ({"variable": 3}, "variable names an entry"),
        ({"variable": "crp", "skewed_ok": ""}, "skewed_ok is a sentence"),
        ({"variable": "crp", "skewed_ok": " \t"}, "skewed_ok is a sentence"),
        ({"variable": "crp", "skewed_ok": 1}, "skewed_ok is a sentence"),
        ({"variable": "crp", "skewed_ok": ["a reason"]}, "skewed_ok is a sentence"),
        ({"skewed_ok": "a reason"}, "names its variable"),
    ]
    for at, (given, said) in enumerate(refused):
        with pytest.raises(ValueError, match=said):
            em.value(f"bad.{at}", 1, **given)


def test_a_statistic_says_what_it_belongs_to(scratch: Path) -> None:
    """Item 13: a p value names its estimate and family, a share its counts, and a family
    its correction; what makes no sense is refused at the emitter."""
    em = emitter(scratch)
    em.value("or.p", 0.012, digits=3, of="or.point", family="secondary")
    em.value("female.pct", 52.1, digits=1, of="female.n", over="cohort.n")
    em.correction("secondary", "holm")
    em.correction("exploratory", "none", reason="hypothesis-generating")
    document = em.document()
    assert document["values"]["or.p"]["of"] == "or.point"
    assert document["values"]["or.p"]["family"] == "secondary"
    assert document["values"]["female.pct"]["over"] == "cohort.n"
    assert document["corrections"] == {
        "secondary": {"method": "holm"},
        "exploratory": {"method": "none", "reason": "hypothesis-generating"},
    }
    with pytest.raises(ValueError, match="numerator"):
        em.value("x.pct", 1, over="cohort.n")
    with pytest.raises(ValueError, match="family is of p values"):
        em.value("y.pct", 1, of="a", over="b", family="secondary")
    with pytest.raises(ValueError, match="needs its reason"):
        em.correction("other", "none")
    with pytest.raises(ValueError, match="declared twice"):
        em.correction("secondary", "bonferroni")


def _meddra(scratch: Path, first_line: str) -> Path:
    """A MedDRA ASCII release's `meddra_release.asc`, as the analysis has it."""
    folder = scratch / "data" / "MedAscii"
    folder.mkdir(parents=True)
    path = folder / "meddra_release.asc"
    path.write_text(first_line + "\n", encoding="utf-8")
    return path


def test_a_dictionary_is_its_release_as_the_analysis_has_it(scratch: Path) -> None:
    _meddra(scratch, "26.1$English$$$$")
    em = emitter(scratch)
    assert em.dictionary("MedDRA", release_file="data/MedAscii/meddra_release.asc") == "26.1"
    assert em.dictionary("WHODrug", "Global  B3 March 2025") == "Global B3 March 2025"
    assert em.dictionary("ICD-10", "2019") == "2019"
    document = em.document()
    values = document["values"]
    assert values["dictionary.meddra"] == {
        "value": "26.1", "display": "26.1", "label": True, "role": "dictionary",
    }  # fmt: skip
    assert values["dictionary.icd_10"]["role"] == "dictionary"
    assert [i["path"] for i in document["provenance"]["inputs"]] == [
        "data/MedAscii/meddra_release.asc"
    ]


@pytest.mark.parametrize(
    ("call", "says"),
    [
        (lambda em: em.dictionary("MedDRA", "27.0",
                                  release_file="data/MedAscii/meddra_release.asc"),
         "was given, and meddra_release.asc says '26.1'"),
        (lambda em: em.dictionary("WHODrug"), "give its release"),
        (lambda em: em.dictionary("2019", "2019"), "named by its name"),
        (lambda em: em.dictionary("MedDRA", release_file="data/none.asc"), "no file"),
        # Round 1 of #287: R printed 27.0 as "27", and a number has no digits of its own.
        (lambda em: em.dictionary("MedDRA", 27.0), "give the release as text"),
    ],
    ids=["disagrees with its file", "no release", "no name", "no file", "a number"],
)
def test_a_dictionary_whose_release_cannot_be_had_is_refused(scratch, call, says) -> None:
    _meddra(scratch, "26.1$English$$$$")
    with pytest.raises((ValueError, FileNotFoundError), match=re.escape(says)):
        call(emitter(scratch))


@pytest.mark.parametrize("first_line", ["English$26.1$", "", "MedDRA 26.1"])
def test_a_release_file_that_does_not_open_with_a_version_is_refused(
    scratch: Path, first_line: str
) -> None:
    _meddra(scratch, first_line)
    with pytest.raises(ValueError, match="does not open with a MedDRA version"):
        emitter(scratch).dictionary("MedDRA", release_file="data/MedAscii/meddra_release.asc")


def test_a_unit_missing_in_a_row_the_model_used_is_refused(scratch: Path) -> None:
    """Round 1 of #268: a missing unit was a unit of its own in Python and one in all in R."""
    pd = pytest.importorskip("pandas")
    smf = pytest.importorskip("statsmodels.formula.api")

    data = pd.DataFrame({"y": [1.0, 2.0, 3.0, 4.0, 5.0], "x": [1.0, 2.0, 3.0, 4.0, 6.0],
                         "pid": [1.0, 1.0, float("nan"), 2.0, 2.0]})  # fmt: skip
    fit = smf.ols("y ~ x", data).fit()
    with pytest.raises(ValueError, match="missing in 1 of the rows"):
        emitter(scratch).model("m", fit, name="M", unit="pid")


def test_a_card_records_an_offset_or_an_exposure(scratch: Path) -> None:
    """Round 1 of #289: a Poisson model of an event with a person-time offset is a rate
    model, and G15 has to know the offset is there."""
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    sm = pytest.importorskip("statsmodels.api")
    smf = pytest.importorskip("statsmodels.formula.api")

    data = pd.DataFrame({"event": [0, 1, 0, 1, 0, 0, 1, 0], "x": [1, 2, 3, 4, 5, 6, 7, 8],
                         "time": [2.0, 3.0, 1.5, 4.0, 2.5, 3.5, 1.0, 2.0]})  # fmt: skip
    em = emitter(scratch)
    poisson = sm.families.Poisson()
    em.model("rate", smf.glm("event ~ x", data, family=poisson,
                             offset=np.log(data["time"])).fit(), name="Rate")  # fmt: skip
    em.model("exposure", smf.glm("event ~ x", data, family=poisson,
                                 exposure=data["time"]).fit(), name="Exposure")  # fmt: skip
    em.model("risk", smf.glm("event ~ x", data, family=poisson).fit(), name="Risk")
    # Round 2 of #289: the discrete Poisson model takes an offset too; and a constant offset
    # or exposure is the intercept's, which makes no rate.
    em.model("discrete", smf.poisson("event ~ x", data, offset=np.log(data["time"]))
             .fit(disp=0), name="Discrete")  # fmt: skip
    em.model("nought", smf.glm("event ~ x", data, family=poisson,
                               offset=np.zeros(len(data))).fit(), name="Nought")  # fmt: skip
    constant = smf.glm("event ~ x", data, family=poisson, exposure=np.full(len(data), 2.0))
    em.model("constant", constant.fit(), name="Constant")
    models = em.document()["models"]
    assert models["rate"]["offset"] is True and models["exposure"]["offset"] is True
    assert models["discrete"]["offset"] is True
    assert not {"risk", "nought", "constant"} & {k for k, m in models.items() if "offset" in m}


def test_a_card_records_the_rows_its_fit_used(scratch: Path) -> None:
    """Item 36: a covariate's missing value drops a row from the adjusted fit only, and the
    two cards said nothing of which rows each used."""
    pd = pytest.importorskip("pandas")
    smf = pytest.importorskip("statsmodels.formula.api")
    from manuscript_guard.emit_models import rows_digest

    data = pd.DataFrame({"y": [1.0, 2.0, 3.0, 4.0, 5.0, 7.0], "x": [1.0, 2.0, 3.0, 4.0, 6.0, 5.0],
                         "z": [0.0, 1.0, float("nan"), 1.0, 0.0, 1.0]},
                        index=[10, 11, 12, 13, 14, 15])  # fmt: skip
    em = emitter(scratch)
    em.model("crude", smf.ols("y ~ x", data).fit(), name="Crude")
    em.model("adjusted", smf.ols("y ~ x + z", data).fit(), name="Adjusted")
    models = em.document()["models"]
    assert models["crude"]["rows_sha256"] == rows_digest(["10", "11", "12", "13", "14", "15"])
    assert models["adjusted"]["rows_sha256"] == rows_digest(["10", "11", "13", "14", "15"])


def test_rows_that_share_a_label_are_not_told_apart(scratch: Path) -> None:
    """Known gaps (round 1 of #289): the digest is of the labels, so where two rows share
    one, a fit without the first and a fit without the second record the same rows."""
    pd = pytest.importorskip("pandas")
    smf = pytest.importorskip("statsmodels.formula.api")

    rows = {"y": [1.0, 2.0, 3.0, 4.0, 5.0, 7.0], "x": [1.0, 2.0, 3.0, 4.0, 6.0, 5.0]}
    first = pd.DataFrame({**rows, "z": [None, 1.0, 0.0, 1.0, 0.0, 1.0]}, index=[0, 0, 1, 1, 2, 2])
    second = pd.DataFrame({**rows, "z": [0.0, None, 0.0, 1.0, 0.0, 1.0]}, index=[0, 0, 1, 1, 2, 2])
    em = emitter(scratch)
    em.model("first", smf.ols("y ~ x + z", first).fit(), name="First")
    em.model("second", smf.ols("y ~ x + z", second).fit(), name="Second")
    models = em.document()["models"]
    assert models["first"]["rows_sha256"] == models["second"]["rows_sha256"]


# ------------------------------------------------------------ the project's classifier


def test_a_paper_yaml_that_cannot_be_read_is_named_when_a_cell_is_refused(
    scratch: Path, capsys
) -> None:
    """Found taking a real paper through the loop: a paper.yaml holding a backspace did not
    parse, the emitter fell back to the shipped classifier without a word, the project's
    `terms:` vanished, and the error named a table cell. The analysis still runs; the
    failure says that the project could not be loaded, and why."""
    paper = scratch / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8") + "terms:\n  - E2a\n", encoding="utf-8")
    em = emitter(scratch)
    em.table("arms", ["Arm", "n"], [["E2a", 3]])
    write(em)  # the term is the project's, and the cell is not a claim
    paper.write_text(paper.read_text(encoding="utf-8").replace('"T"', '"T\b"'),
                     encoding="utf-8")  # fmt: skip
    em = emitter(scratch)
    em.table("arms", ["Arm", "n"], [["E2a", 3]])
    with pytest.raises(DisplayError) as refused:
        em.write()
    said = str(refused.value)
    assert "E2a" in said
    assert "the project could not be loaded" in said and "#x0008" in said, said
    assert "the project could not be loaded" in capsys.readouterr().err
    # Without a paper.yaml there is nothing to name: the shipped classifier is the one.
    paper.unlink()
    em = emitter(scratch)
    em.value("n", 1)
    em.write()
    assert "paper.yaml" not in capsys.readouterr().err


def test_an_authors_yaml_that_cannot_be_read_is_not_blamed_on_paper_yaml(
    scratch: Path, capsys
) -> None:
    """F07 of the Known-gaps triage: with a sound paper.yaml holding `terms: [E2a]` and an
    authors.yaml that does not parse, a refused cell said paper.yaml could not be read, and
    the parse error after it named authors.yaml. It says the project could not be loaded. A
    known gap still (DESIGN.md, Known gaps, "An authors.yaml the Python emitter cannot read
    costs it the project's terms"): the analysis runs on with the shipped classifier, and
    the project's terms are lost."""
    paper = scratch / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8") + "terms:\n  - E2a\n", encoding="utf-8")
    em = emitter(scratch)
    em.table("arms", ["Arm", "n"], [["E2a", 3]])
    write(em)  # the other side: with authors.yaml absent, the term is the project's
    (scratch / "authors.yaml").write_text("authors: [unclosed\n", encoding="utf-8")
    em = emitter(scratch)
    em.table("arms", ["Arm", "n"], [["E2a", 3]])
    with pytest.raises(DisplayError) as refused:
        em.write()
    said = str(refused.value)
    loaded = ("the project could not be loaded, so paper.yaml's terms and conventions were "
              "not applied")  # fmt: skip
    assert loaded in said and "paper.yaml could not be read" not in said
    assert "authors.yaml" in said.split(loaded, 1)[1], said
    assert loaded in capsys.readouterr().err
    # The analysis runs on: a fragment with no cell the project's terms decide is written.
    em = emitter(scratch)
    em.value("n", 1)
    assert em.write().is_file()


# ---------------------------------------------- a value that is no number to print (item 10)
#
# Found writing a real paper (2026-11-26): in R, `em$value(key, NaN, digits = 2)` stopped with
# R's own "missing value where TRUE/FALSE needed", in the session's language and naming no key;
# here, the same call printed "nan" into the fragment. Both now refuse, naming the key and what
# the value is.

NAN, INF = float("nan"), float("inf")


@pytest.mark.parametrize(
    ("call", "says"),
    [
        (lambda em: em.value("ror.point", NAN, digits=2), "ror.point: the value is NaN"),
        (lambda em: em.value("ror.point", NAN, display="NaN"), "ror.point: the value is NaN"),
        (lambda em: em.value("ror.point", INF, digits=2), "ror.point: the value is infinite"),
        (lambda em: em.value("ror.point", -INF, digits=2), "ror.point: the value is infinite"),
        (lambda em: em.parameter("alpha", NAN), "param.alpha: the value is NaN"),
        (lambda em: em.interval("ror", NAN, 1.0, 2.0, digits=2), "ror.point: the value is NaN"),
        (lambda em: em.interval("ror", 1.5, NAN, 2.0, digits=2), "ror.ci_low: the value is NaN"),
        (lambda em: em.interval("ror", 1.5, 1.0, INF, digits=2),
         "ror.ci_high: the value is infinite"),
        (lambda em: em.table("t", ["a"], [[NAN]], digits=1),
         "table 't' row 0 column 0: the value is NaN"),
        (lambda em: em.table("t", ["a"], [[em.cell("{} (n)", (NAN, 1))]]),
         "table 't' row 0 column 0: the value is NaN"),
    ],
)
def test_a_value_that_is_no_number_is_refused_naming_its_key(scratch: Path, call, says) -> None:
    with pytest.raises(DisplayError) as refused:
        call(emitter(scratch))
    message = str(refused.value)
    assert message.startswith(says), message
    assert "there is no number to print" in message
    # The hint that `digits=` is missing is not what is wrong with it.
    assert "Pass `digits=`" not in message


def test_a_missing_value_with_a_display_is_still_what_the_paper_prints(scratch: Path) -> None:
    """None with a display was taken before, and is: the author says what the paper prints
    where there is no number. A NaN has no display, since none renders it."""
    em = emitter(scratch)
    em.value("ror.adjusted", None, display="not estimable")
    assert em.document()["values"]["ror.adjusted"]["display"] == "not estimable"
    with pytest.raises(DisplayError, match="ror.point: the value is NaN"):
        em.value("ror.point", NAN, display="not estimable")


def test_a_numpy_nan_is_refused_as_a_float_nan_is(scratch: Path) -> None:
    numpy = pytest.importorskip("numpy")
    with pytest.raises(DisplayError, match="ror.point: the value is NaN"):
        emitter(scratch).value("ror.point", numpy.float32("nan"), digits=2)


def test_pandas_na_is_refused_as_r_s_na_is(scratch: Path) -> None:
    pandas = pytest.importorskip("pandas")
    with pytest.raises(DisplayError, match="cohort.n: the value is NA"):
        emitter(scratch).value("cohort.n", pandas.NA)


# Round 1 of #812.


def test_an_infinity_with_a_display_its_check_accepts_is_taken_as_before(scratch: Path) -> None:
    """An unbounded upper limit from an exact test is printed as a comparator."""
    from manuscript_guard.contracts.values import derive_display

    em = emitter(scratch)
    em.value("or.ci_high", INF, display=">100")
    assert em.document()["values"]["or.ci_high"]["display"] == ">100"
    # And as `check` reads the fragment back.
    assert derive_display("or.ci_high", INF, ">100", None) == ">100"


def test_an_infinity_with_no_display_is_told_to_say_what_is_printed(scratch: Path) -> None:
    with pytest.raises(DisplayError) as refused:
        emitter(scratch).value("or.ci_high", INF, digits=2)
    assert "the value is infinite" in str(refused.value)
    assert "`display`" in str(refused.value) and ">100" in str(refused.value)


@pytest.mark.parametrize("kind", ["NA", "NaT", "numpy NaT"])
def test_a_missing_value_of_pandas_or_numpy_is_refused_whatever_its_display(
    scratch: Path, kind: str
) -> None:
    """It never reaches json.dumps, which raised on pandas' NA (round 1 of #812)."""
    pandas = pytest.importorskip("pandas")
    numpy = pytest.importorskip("numpy")
    value = {"NA": pandas.NA, "NaT": pandas.NaT, "numpy NaT": numpy.datetime64("NaT")}[kind]
    with pytest.raises(DisplayError, match="cohort.n: the value is NA"):
        emitter(scratch).value("cohort.n", value, display="not available")


@pytest.mark.parametrize("display", ["NaN", "nan", "Inf", "-Inf", "inf", "NULL", "None", "NONE"])
def test_a_display_that_spells_a_missing_value_is_refused_naming_the_key(
    scratch: Path, display: str
) -> None:
    from manuscript_guard.contracts.values import derive_display

    with pytest.raises(DisplayError) as refused:
        emitter(scratch).value("ror.adjusted", None, display=display)
    message = str(refused.value)
    assert message.startswith(f"ror.adjusted: the value is None, and its display {display!r} "
                              "spells a missing value"), message  # fmt: skip
    # Not as `check` reads a fragment or the ledger written before: round 2 of #812 keeps the
    # rule to the emitters.
    assert derive_display("ror.adjusted", None, display, None) == display


@pytest.mark.parametrize("display", ["NA", "na", "not applicable", "nan\u00a0", " None"])
def test_a_display_that_is_not_exactly_a_spelling_is_the_author_s(
    scratch: Path, display: str
) -> None:
    """ "NA", not applicable, is something papers print (round 2 of #812); a spelling with
    white space around it is not one, as R compares it, untrimmed."""
    em = emitter(scratch)
    em.value("ror.adjusted", None, display=display)
    assert em.document()["values"]["ror.adjusted"]["display"] == display


@pytest.mark.parametrize(
    ("value", "display", "taken"),
    [
        (INF, ">100", True), (INF, "\u2265100", True), (INF, ">=100", True),
        (INF, "7.02", False), (INF, "<100", False), (INF, "\u2264100", False),
        (-INF, "<-100", True), (-INF, "\u2264-100", True), (-INF, "<=-100", True),
        (-INF, "100", False), (-INF, "-100", False), (-INF, ">-100", False),
        (INF, "100+", True), (-INF, "100+", False),
    ],
)  # fmt: skip
def test_an_infinity_takes_only_a_comparator_on_its_own_side(
    scratch: Path, value: float, display: str, taken: bool
) -> None:
    """Round 2 of #812: a number's tolerance is infinite for an infinite value, so "7.02"
    was taken for an unbounded limit, at emit time and as `check` reads a fragment."""
    from manuscript_guard.contracts.values import derive_display

    if taken:
        emitter(scratch).value("or.ci_high", value, display=display)
        assert derive_display("or.ci_high", value, display, None) == display
        return
    with pytest.raises(DisplayError, match="or.ci_high: "):
        emitter(scratch).value("or.ci_high", value, display=display)
    with pytest.raises(DisplayError, match="or.ci_high: "):
        derive_display("or.ci_high", value, display, None)


def test_an_infinite_bound_of_an_interval_is_told_to_go_through_value(scratch: Path) -> None:
    with pytest.raises(DisplayError) as refused:
        emitter(scratch).interval("ror", 1.5, 1.0, INF, digits=2)
    message = str(refused.value)
    assert message.startswith("ror.ci_high: the value is infinite")
    assert 'value("ror.ci_high", ..., display=">100", bounds="ror.point", bound="high")' \
        in message, message
    assert 'value("ror.point", ...)' in message and "A control cannot have an open end" in message


@pytest.mark.parametrize(
    ("call", "says"),
    [
        (lambda em: em.interval("ror", INF, 1.0, 2.0, digits=2), "ror.point"),
        (lambda em: em.interval("ror", 1.5, -INF, 2.0, digits=2), "ror.ci_low"),
        (lambda em: em.control("control.x", 1.5, 1.0, INF, digits=2), "control.x.ci_high"),
    ],
)
def test_an_infinite_point_or_end_is_told_how_to_emit_an_open_end(
    scratch: Path, call, says: str
) -> None:
    """Round 3 of #812: the advice named a `display` neither call takes, and an infinite
    point was told to give one."""
    with pytest.raises(DisplayError) as refused:
        call(emitter(scratch))
    message = str(refused.value)
    assert message.startswith(f"{says}: the value is infinite"), message
    assert "interval() and control() take no display" in message
    assert "A control cannot have an open end" in message
    if says == "ror.ci_low":
        assert 'value("ror.ci_low", ..., display="<-100", bounds="ror.point", bound="low")' \
            in message, message


def test_an_infinity_is_written_as_json_reads_it_back(scratch: Path) -> None:
    """As the R emitter writes it (round 2 of #812): Infinity, read back as the number."""
    em = emitter(scratch)
    em.value("or.ci_high", INF, display=">100")
    path = em.write()
    assert '"value": Infinity' in path.read_text(encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8"))["values"]["or.ci_high"]["value"] == INF


def test_an_interval_refuses_a_key_already_emitted_before_writing_any(scratch: Path) -> None:
    em = emitter(scratch)
    em.value("ror.ci_low", 1.0, digits=2)
    with pytest.raises(ValueError, match="'ror.ci_low' emitted twice"):
        em.interval("ror", 1.5, 1.0, 2.0, digits=2)
    assert set(em.document()["values"]) == {"ror.ci_low"}


@pytest.mark.parametrize(
    "call",
    [
        lambda em: em.interval("ror", 1.5, NAN, 2.0, digits=2),
        lambda em: em.interval("ror", 1.5, 1.0, INF, digits=2),
        lambda em: em.interval("ror", 1.5, 1.6, 2.0, digits=2),  # does not bracket
        lambda em: em.interval("ror", 1.5, 0.001, 2.0, digits=2),  # rounds to 0.00
        lambda em: em.control("control.headache", 1.5, NAN, 2.0, digits=2),
    ],
)
def test_a_refused_interval_or_control_leaves_no_key_behind(scratch: Path, call) -> None:
    """The estimate was recorded before its bounds were read, so a script that caught the
    refusal and called again failed "'ror.point' emitted twice" (round 1 of #812)."""
    em = emitter(scratch)
    with pytest.raises(DisplayError):
        call(em)
    assert em.document()["values"] == {}
    em.interval("ror", 1.5, 1.0, 2.0, digits=2)
    assert set(em.document()["values"]) == {"ror.point", "ror.ci_low", "ror.ci_high"}


# ------------------------------------------------------------- the ledger, entry by entry

_LEDGER = """schema: manuscript-guard/ledger/1
entries:
  - key: a.one
    value: 1
    # read by the check
    quote: one
  - key: b.two
    value: 2
"""


def _with_ledger(scratch: Path, text: str, folder: str = "literature") -> Path:
    (scratch / folder).mkdir(exist_ok=True)
    (scratch / folder / "ledger.yaml").write_text(text, encoding="utf-8")
    return scratch / folder / "ledger.yaml"


def test_an_entry_s_text_holds_its_comments_and_not_the_next_entry_s(scratch: Path) -> None:
    """A comment inside an entry is its text, so a changed comment makes what read it
    stale; the next entry is not (DESIGN.md, Known gaps)."""
    from manuscript_guard.ledger_entries import entry_digests

    before = entry_digests(_LEDGER)
    after = entry_digests(_LEDGER.replace("# read by the check", "# read by two checks"))
    assert after["a.one"] != before["a.one"] and after["b.two"] == before["b.two"]


def test_an_entry_of_a_ledger_in_flow_style_is_refused(scratch: Path) -> None:
    """A ledger written in flow style has no entry whose text can be told from the rest,
    and `literature()` refuses to guess (DESIGN.md, Known gaps)."""
    _with_ledger(scratch, "schema: manuscript-guard/ledger/1\n"
                          "entries: [{key: a.one, value: 1}]\n")  # fmt: skip
    with pytest.raises(ValueError, match="not an item of the block list"):
        emitter(scratch).literature("a.one")


def test_literature_reads_the_ledger_and_not_the_attested_values(scratch: Path) -> None:
    """`literature()` reads `ledger.yaml`, where `paths.literature` names its folder; a key
    of `attested.yaml` is no entry of it (DESIGN.md, Known gaps)."""
    paper = scratch / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8") + "paths:\n  literature: sources\n",
                     encoding="utf-8")  # fmt: skip
    _with_ledger(scratch, _LEDGER, "sources")
    (scratch / "sources" / "attested.yaml").write_text(
        "schema: manuscript-guard/attested/1\nentries:\n  - key: c.three\n    value: 3\n",
        encoding="utf-8")  # fmt: skip
    em = emitter(scratch)
    assert em.literature("b.two") == 2
    with pytest.raises(ValueError, match="has no entry of that key"):
        em.literature("c.three")
    [record] = em.document()["provenance"]["inputs"]
    ledger = scratch / "sources" / "ledger.yaml"
    assert record["path"] == "sources/ledger.yaml"
    assert record["sha256"] == input_digest(ledger) and record["raw_sha256"] == sha256_of(ledger)
    assert list(record["entries"]) == ["b.two"]


def test_a_value_names_its_places_in_the_inputs_it_read(scratch: Path) -> None:
    """Drug_Japan D30: `at` names where in an input a value was read, one place or several,
    each a path and a row (with a column), a line, a page or a cell, or none for the whole
    file; `computed=True` says it was computed from its place. The places are recorded in one
    order of fields, the path as the input is recorded, the fragment is one the results
    schema takes and the loader reads back, and a place that is not one is refused when the
    value is given."""
    from manuscript_guard.contracts import load_results

    data = scratch / "data"
    data.mkdir()
    for name in ("x.csv", "notes.txt", "r.pdf", "b.xlsx"):
        (data / name).write_bytes(b"1\n")
    em = Emitter(scratch / "analysis" / "run.py", root=scratch,
                 inputs=["data/x.csv", "data/notes.txt", "data/r.pdf", "data/b.xlsx"])  # fmt: skip
    em.value("a.row", 4, at={"column": "n", "row": 468, "path": "data/x.csv"})
    em.value("a.many", 4, at=[{"path": "data/notes.txt", "line": 2},
                              {"path": data / "r.pdf", "page": 3},
                              {"path": "data/b.xlsx", "cell": "'My sheet'!B4"}])  # fmt: skip
    em.value("a.share", 4, at={"path": "data/x.csv", "row": 2, "computed": True})
    em.value("a.whole", 4, at={"path": "data/x.csv", "computed": False})
    em.value("a.none", 4)
    values = em.document()["values"]
    assert values["a.row"]["at"] == [{"path": "data/x.csv", "row": 468, "column": "n"}]
    assert list(values["a.row"]["at"][0]) == ["path", "row", "column"]
    assert values["a.many"]["at"] == [{"path": "data/notes.txt", "line": 2},
                                      {"path": "data/r.pdf", "page": 3},
                                      {"path": "data/b.xlsx", "cell": "'My sheet'!B4"}]  # fmt: skip
    assert values["a.share"]["at"] == [{"path": "data/x.csv", "row": 2, "computed": True}]
    assert values["a.whole"]["at"] == [{"path": "data/x.csv"}]
    assert "at" not in values["a.none"]
    write(em)
    results, report = load_results(scratch / "results")
    assert report.ok, report.render()
    assert results.values["a.many"].at[2] == {"path": "data/b.xlsx", "cell": "'My sheet'!B4"}
    for wrong, said in [
        ({"path": "data/x.csv", "row": 0}, "whole number from 1"),
        ({"path": "data/x.csv", "row": True}, "whole number from 1"),
        ({"path": "data/x.csv", "row": 2.0}, "whole number from 1"),
        ({"path": "data/x.csv", "row": 2, "line": 3}, "not both"),
        ({"path": "data/x.csv", "column": "n"}, "narrows a row"),
        ({"path": "data/x.csv", "sheet": "A"}, "has no sheet"),
        ({"path": "data/b.xlsx", "cell": "B4"}, "as Excel writes one"),
        ({"path": "data/b.xlsx", "cell": "S!b4"}, "as Excel writes one"),
        ({"path": " "}, "with `path`"),
        ({"row": 2}, "with `path`"),
        ({"path": "data/x.csv", "computed": "yes"}, "True or False"),
        ([], "or a list of places"),
        ("data/x.csv", "or a list of places"),
        (["data/x.csv"], "a mapping"),
    ]:
        with pytest.raises(ValueError, match=re.escape(said)):
            em.value("a.wrong", 4, at=wrong)


def test_the_results_schema_refuses_a_place_that_is_not_one(scratch: Path) -> None:
    """A fragment written by hand, or by another emitter, is held to the place `value()`
    records: two kinds at once, a column with no row, a row of 0, a cell not as Excel
    writes it, and `computed: false`, which is never written."""
    from manuscript_guard.contracts._schema import validate

    em = emitter(scratch)
    em.value("a", 4)
    document = em.document()
    path = scratch / "results" / "probe.json"
    assert validate(document, "results", path).ok
    document["values"]["a"]["at"] = [{"path": "x.csv", "row": 2, "column": "n"}]
    assert validate(document, "results", path).ok
    for wrong in ({"path": "x.csv", "row": 2, "page": 1}, {"path": "x.csv", "column": "n"},
                  {"path": "x.csv", "row": 0}, {"path": "x.xlsx", "cell": "B4"},
                  {"path": "x.csv", "computed": False}, {"row": 2},
                  {"path": "x.csv", "sheet": "A"}):  # fmt: skip
        document["values"]["a"]["at"] = [wrong]
        assert not validate(document, "results", path).ok, wrong
    document["values"]["a"]["at"] = []
    assert not validate(document, "results", path).ok
