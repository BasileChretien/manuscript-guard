"""Item 44: `check` ends by saying what it checked, dimension by dimension, what was recorded
and by whom, and what no gate decides."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.assurance import DIMENSIONS, assurance, record_verified
from manuscript_guard.contracts import load_project
from manuscript_guard.findings import Finding, Report


def _said(root: Path, report: Report | None = None) -> list[str]:
    project, _ = load_project(root)
    return assurance(report or Report(), project)


def test_check_says_what_each_dimension_rests_on_and_keeps_its_exit_code(
    project: Path, capsys
) -> None:
    from manuscript_guard.cli import main

    code = main(["check", str(project)])
    printed = capsys.readouterr().out
    block = printed[printed.index("What was checked, by what"):]
    names = [line.strip() for line in block.splitlines() if line.startswith("  ") and
             not line.startswith("    ")]  # fmt: skip
    assert names == [dimension.name for dimension in DIMENSIONS]
    assert "    not checked: whether the design supports the conclusion" in block
    assert "    recorded:    no review of the design" in block
    assert "by Ada Example" in block and "by Claude Code" in block
    assert "score" in block.splitlines()[0]
    assert printed.rstrip().splitlines()[-1].endswith(("warnings", "warning", "hidden."))
    # The JSON carries the same lines, so that a report kept apart from its run says them.
    assert code == main(["check", str(project), "--json"])
    said = json.loads(capsys.readouterr().out)
    assert said["assurance"][0].startswith("What was checked, by what")
    assert "\n".join(said["assurance"]) in printed


def test_a_run_of_verify_is_said_until_the_results_change(project: Path) -> None:
    """`verify` re-runs the analysis and was said nowhere; `check` had no way to say it."""
    from manuscript_guard.verify import Comparison, VerifyReport

    assert "    recorded:    no run of `verify` in this checkout" in _said(project)
    loaded, _ = load_project(project)
    agreed = tuple(map(str, range(31)))
    record_verified(loaded, VerifyReport([Comparison("01.json", agreed=agreed)]))
    [line] = [line for line in _said(project) if "`verify` re-ran" in line]
    assert line.endswith(": 31 of 31 values reproduced")
    fragment = next((project / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["cohort.n_reports"]["display"] = "4001"
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    [line] = [line for line in _said(project) if "`verify` re-ran" in line]
    assert line.endswith("; the results have changed since")


def test_a_run_of_verify_that_left_a_fragment_out_says_so(project: Path) -> None:
    """Round 1 of #306: a fragment skipped (no Rscript) or whose script failed was left out of
    the count, and `check` said "reproduced 31 of 31 values" of an analysis not all re-run."""
    from manuscript_guard.verify import Comparison, VerifyReport

    loaded, _ = load_project(project)
    agreed = tuple(f"v{n}" for n in range(31))
    for name, keys in (("02_model.json", ("m.point", "m.ci_low")), ("03_r.json", ("r.n",))):
        values = {key: {"value": 1, "display": "1"} for key in keys}
        (project / "results" / name).write_text(json.dumps({"values": values}), "utf-8")
    # As verify builds them: a script that failed carries its error and no values (round 2).
    failed = Comparison("02_model.json", ran=False, error="02_model.py exited 1")
    run = VerifyReport([Comparison("01_disproportionality.json", agreed=agreed), failed],
                       skipped=[("03_r.json", "no runner for .R on this machine")])  # fmt: skip
    record_verified(loaded, run)
    [line] = [line for line in _said(project) if "`verify`" in line]
    assert line.endswith("31 of 34 values reproduced; 2 fragments not re-run; it did not pass")
    skipped = VerifyReport([Comparison("01_disproportionality.json", agreed=agreed)],
                           skipped=[("03_r.json", "no runner for .R on this machine")])  # fmt: skip
    record_verified(loaded, skipped)
    [line] = [line for line in _said(project) if "`verify`" in line]
    assert line.endswith("31 of 32 values reproduced; 1 fragment not re-run")
    record_verified(loaded, VerifyReport([Comparison("01.json", agreed=agreed)]))
    [line] = [line for line in _said(project) if "`verify`" in line]
    assert line.endswith(": 31 of 31 values reproduced")
    # Round 2 of #306: a version other on the re-run is a value that was not reproduced.
    other = Comparison("01.json", agreed=agreed,
                       environment=(("software.python", "3.12.3", "3.13.0"),))  # fmt: skip
    record_verified(loaded, VerifyReport([other]))
    [line] = [line for line in _said(project) if "`verify`" in line]
    assert line.endswith(": 31 of 32 values reproduced")


def test_a_reporting_checklist_that_stops_its_gate_is_said_under_reporting(project: Path) -> None:
    """Round 1 of #306: the reporting gate stops under the name G8r, while its findings are
    G5's, and its failure was counted in no dimension."""
    stopped = Finding(gate="G8r", code="gate-errored", message="G8r could not run")
    [line] = [line for line in _said(project, Report((stopped,))) if "G4, G5, G13" in line]
    assert "G4, G5, G13: 1 failing, 0 warnings; G5 did not run" in line


def test_an_attested_file_of_another_shape_says_nothing_of_it(project: Path) -> None:
    attested = project / "literature" / "attested.yaml"
    attested.write_text("schema: manuscript-guard/attested/1\nentries: 3\n", encoding="utf-8")
    assert not [line for line in _said(project) if "attested" in line]


def test_a_gate_that_did_not_run_or_read_nothing_is_said(project: Path) -> None:
    stopped = Finding(gate="G15", code="gate-errored", message="G15 could not run")
    report = Report((stopped,), {"analysis_files": 2, "design_sections": 0})
    [line] = [line for line in _said(project, report) if "G9, G12, G15" in line]
    assert line.endswith("G9, G12, G15: 1 failing, 0 warnings; G15 did not run; G12 read nothing")


def test_a_gate_stopped_by_an_unreadable_manuscript_is_said_to_have_read_nothing(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Assurance and verify"): with the manuscript not
    UTF-8, G2 and G7 stop on it, and `check` says they read nothing, not that they did not
    run."""
    from manuscript_guard.cli import main

    path = project / "manuscript" / "main.md"
    path.write_bytes(path.read_bytes() + b"\nThe caf\xe9 saw 4321 patients.\n")
    main(["check", str(project), "--json"])
    lines = json.loads(capsys.readouterr().out)["assurance"]
    [line] = [line for line in lines if "G2, G3, G7, G8:" in line]
    assert line.endswith("G2, G3, G7, G8: 0 failing, 0 warnings; G2, G7 read nothing")
    assert not [line for line in lines if "did not run" in line]


def test_the_findings_of_g0_and_the_build_fall_in_no_dimension(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "Assurance and verify"): a failure of G0 or of the
    build is counted under no dimension, where one of G1 is counted under its own."""
    report = Report((Finding(gate="G0", code="schema-violation", message="paper.yaml"),
                     Finding(gate="BUILD", code="rule-opens-a-block", message="a rule"),
                     Finding(gate="G1", code="input-changed", message="data")))  # fmt: skip
    checked = [line for line in _said(project, report) if "checked:" in line
               and "not checked" not in line]  # fmt: skip
    assert [line.split(": ")[2].split(";")[0] for line in checked] == [
        "1 failing, 0 warnings", *["0 failing, 0 warnings"] * (len(DIMENSIONS) - 1)
    ]  # fmt: skip


def test_a_run_of_verify_is_not_stale_when_the_scripts_or_the_data_change(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "Assurance and verify"): verification is stale
    against the results fragments only, so an edited script and edited data leave it said as
    it was (`test_a_run_of_verify_is_said_until_the_results_change` holds the other side)."""
    from manuscript_guard.verify import Comparison, VerifyReport

    loaded, _ = load_project(project)
    record_verified(loaded, VerifyReport([Comparison("01.json", agreed=("a",))]))
    [before] = [line for line in _said(project) if "`verify` re-ran" in line]
    script = project / "analysis" / "01_disproportionality.py"
    script.write_text(script.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    (project / "data" / "reports.csv").write_text("id\n1\n", encoding="utf-8")
    assert [line for line in _said(project) if "`verify` re-ran" in line] == [before]
    assert before.endswith(": 1 of 1 values reproduced")


def test_panel_rounds_are_counted_without_their_panel_and_never_said_stale(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "Assurance and verify"): a round folder is counted
    with no panel beside it, the last round is not said stale when G11 finds it stale, and a
    folder named with a superscript digit raises."""
    from manuscript_guard.running import run_all

    said = "    recorded:    13 panel rounds read; the last, round 13, by Claude Code on 2026-11-10"
    assert said in _said(project)
    main = project / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8").replace("Several limitations",
                                                             "Many limitations"),
                    encoding="utf-8")  # fmt: skip
    report, *_ = run_all(project)
    assert "review-stale" in {f.code for f in report.findings}, report.render(project)
    assert said in _said(project)
    for panel in (project / "review").glob("panel-*.yaml"):
        panel.unlink()
    assert said in _said(project)
    folder = project / "review" / "round-\N{SUPERSCRIPT TWO}"
    folder.mkdir()
    (folder / "a.yaml").write_text("reviewed_by: A\nreviewed_on: 2026-01-01\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid literal for int"):
        _said(project)


def test_a_project_with_no_panel_says_so(project: Path) -> None:
    for record in (project / "review").rglob("*.yaml"):
        record.unlink()
    assert "    recorded:    no panel's reading" in _said(project)


@pytest.mark.parametrize(("counts", "said"), [
    ({"sources_cited": 2, "sources_stored": 1, "sources_excepted": 1, "sources_not_gathered": 0},
     "cited works with a stored copy: 1 of 2; 1 with an exception a person signed, saying the "
     "document cannot be had"),
    ({"sources_cited": 3, "sources_stored": 2, "sources_excepted": 0, "sources_not_gathered": 1},
     "cited works with a stored copy: 2 of 3; 1 with neither"),
])  # fmt: skip
def test_the_cited_works_gathered_are_said_under_literature(
    project: Path, counts: dict, said: str
) -> None:
    """G7 counts the cited works stored and those an exception covers (Basile, 2026-12-11): what
    rests on a person's word that the document cannot be had is said as such."""
    assert any(said in line for line in _said(project, Report((), counts)))
    assert not any("cited works with a stored copy" in line
                   for line in _said(project, Report((), {"sources_cited": 0})))  # fmt: skip
