"""A round's panel is `panel-<n>.yaml`, with n from 1 and no zero before it, and no other file.

`panel-01.yaml` beside `panel-1.yaml` was round 1 twice, `panel--1.yaml` was round -1, and a run
asked the engine's own reviewers where the authors had named theirs in `panel-01.yaml`. Another
name is now said, with the name to give the file, and is no round: not to the check, not to what
`review` prints or gives as data, and not to a run, which then sends nothing.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.findings import Finding
from manuscript_guard.gates import check_review
from manuscript_guard.gates.design_review import check_design_rounds, design_panels
from manuscript_guard.gates.review import panels

ONE = "panel-1.yaml"
#: Names that gave a round its number, and what is said of each where no other panel is there.
NUMBERED = {
    "panel-01.yaml": "the panel of round 1 is named panel-1.yaml",
    "panel-007.yaml": "the panel of round 7 is named panel-7.yaml",
    "panel- 1.yaml": "the panel of round 1 is named panel-1.yaml",
    "panel-1_0.yaml": "the panel of round 10 is named panel-10.yaml",
    "panel-\N{FULLWIDTH DIGIT ONE}.yaml": "the panel of round 1 is named panel-1.yaml",
    "panel-0.yaml": "rounds are numbered from 1",
    "panel--1.yaml": "rounds are numbered from 1",
}
#: Names that gave none, and were passed over without a word.
UNNUMBERED = ["panel-one.yaml", "panel-1-copy.yaml", "panel-1.0.yaml", "panel-.yaml"]


def loaded(root: Path):
    return load_project(root)[0]


@pytest.fixture
def read_once(project: Path) -> Path:
    """The example with one round, which one person has read."""
    shutil.rmtree(project / "review")
    assert main(["review", str(project), "--record", "statistics", "--remit", "The numbers.",
                 "--verdict", "pass", "--by", "Ada Example"]) == 0  # fmt: skip
    return project


@pytest.fixture
def planned(project: Path) -> Path:
    """The same of the plan."""
    assert main(["review", str(project), "--design", "--record", "statistics", "--remit",
                 "The plan.", "--verdict", "pass", "--by", "Ada Example"]) == 0  # fmt: skip
    return project


def named(root: Path, name: str, *, beside: bool = False, design: bool = False) -> Path:
    """The round's panel under `name`, in place of its own name or beside it."""
    folder = root / "review" / ("design" if design else "")
    (shutil.copy if beside else shutil.move)(folder / ONE, folder / name)
    return folder / name


def misnamed(root: Path, *, design: bool = False, submission: bool = False) -> list[Finding]:
    check = check_design_rounds if design else check_review
    code = "design-panel-misnamed" if design else "panel-misnamed"
    return [one for one in check(loaded(root), submission=submission).findings
            if one.code == code]  # fmt: skip


def models(root: Path) -> None:
    paper = root / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8") + "\nreview:\n  models: [openai/model-a]\n",
                     encoding="utf-8", newline="\n")  # fmt: skip


def refused(root: Path, capsys, *options: str) -> str:
    """Why `review` refuses, having printed nothing else and written nothing."""
    before = sorted((root / "review").rglob("*"))
    capsys.readouterr()
    assert main(["review", str(root), *options]) == 2
    out, err = capsys.readouterr()
    assert out == "" and sorted((root / "review").rglob("*")) == before
    return err


# ----------------------------------------------------------------------- what is no round's name


@pytest.mark.parametrize("name", NUMBERED)
@pytest.mark.parametrize("design", [False, True], ids=["paper", "plan"])
def test_a_panel_under_another_name_is_no_round_and_is_said(
    request, name: str, design: bool
) -> None:
    root = request.getfixturevalue("planned" if design else "read_once")
    path = named(root, name, design=design)
    assert (design_panels if design else panels)(loaded(root)) == []
    (said,) = misnamed(root, design=design)
    assert said.path == path and said.severity == "warn"
    assert said.message == f"{name} is not read: {NUMBERED[name]}"
    (said,) = misnamed(root, design=design, submission=True)
    assert said.severity == "fail"


@pytest.mark.parametrize("name", UNNUMBERED)
@pytest.mark.parametrize("design", [False, True], ids=["paper", "plan"])
def test_a_file_that_names_no_round_is_said_and_holds_up_nothing(
    request, name: str, design: bool
) -> None:
    """It was never read, and may be a copy or a note: a copy does not start failing a
    submission, as one beside a reading does not (`reading-unnamed`)."""
    root = request.getfixturevalue("planned" if design else "read_once")
    named(root, name, beside=True, design=design)
    assert [n for n, _ in (design_panels if design else panels)(loaded(root))] == [1]
    for submission in (False, True):
        (said,) = misnamed(root, design=design, submission=submission)
        assert said.severity == "warn" and said.message.startswith(f"{name} is not read: ")
        assert "name it panel-2.yaml" in said.hint


def test_the_name_that_is_given_makes_it_the_round_it_was(read_once: Path) -> None:
    before = check_review(loaded(read_once), submission=True)
    path = named(read_once, "panel-01.yaml")
    (said,) = misnamed(read_once)
    assert "name it panel-1.yaml" in said.hint
    path.rename(path.with_name("panel-1.yaml"))
    assert check_review(loaded(read_once), submission=True) == before


@pytest.mark.parametrize("name", [ONE, "panel-10.yaml"])
def test_a_round_s_own_name_is_said_nothing_of(read_once: Path, name: str) -> None:
    if name != ONE:
        named(read_once, name)
    assert [path.name for _n, path in panels(loaded(read_once))] == [name]
    assert misnamed(read_once) == []


@pytest.mark.skipif(os.path.normcase("A") == "A", reason="this system tells the two names apart")
def test_a_name_in_capitals_is_the_same_file_where_the_system_says_so(read_once: Path) -> None:
    """Windows opens `Panel-1.yaml` as `panel-1.yaml`, for the check and for a run alike."""
    named(read_once, "Panel-2.yaml")
    assert [number for number, _path in panels(loaded(read_once))] == [2]
    assert misnamed(read_once) == []


# ------------------------------------------------------------------------ two files of one number


def test_a_second_file_of_a_round_is_not_a_round_and_holds_up_the_submission(
    read_once: Path, capsys
) -> None:
    """Somebody it lists who has not read is not said of it, so that it is there is a failure."""
    path = named(read_once, "panel-01.yaml", beside=True)
    held = yaml.safe_load(path.read_text(encoding="utf-8"))
    held["reviewers"].append({"id": "nobody", "remit": "What no one read."})
    path.write_text(yaml.safe_dump(held), encoding="utf-8")
    (said,) = misnamed(read_once, submission=True)
    assert said.severity == "fail"
    assert said.message == "panel-01.yaml is not read: round 1 has its panel in panel-1.yaml"
    assert "panel-2.yaml" in said.hint
    capsys.readouterr()
    main(["review", str(read_once)])
    assert capsys.readouterr().out.count("round 1: panel-") == 1


def test_a_second_file_of_a_design_round_counts_for_no_second_round(planned: Path) -> None:
    before = check_design_rounds(loaded(planned)).counts
    named(planned, "panel-01.yaml", beside=True, design=True)
    after = check_design_rounds(loaded(planned))
    assert after.counts == before and before["design_rounds"] == 1
    assert [one.code for one in after.findings] == ["design-panel-misnamed"]


@pytest.mark.parametrize("name", NUMBERED)
@pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside"])
def test_as_data_it_is_no_round_and_is_said_of_none(
    read_once: Path, capsys, name: str, beside: bool
) -> None:
    named(read_once, name, beside=beside)
    capsys.readouterr()
    assert main(["review", str(read_once), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert [one["round"] for one in said["rounds"]] == ([1] if beside else [])
    (one,) = [one for one in said["findings"] if one["code"] == "panel-misnamed"]
    assert one["path"].endswith(name)


def test_the_schema_has_no_round_before_the_first() -> None:
    assert load_schema("review-rounds")["$defs"]["round"]["properties"]["round"]["minimum"] == 1


# ------------------------------------------------------------------------------------- the run


@pytest.mark.parametrize("options", [(), ("--round", "1")], ids=["next", "its-own"])
@pytest.mark.parametrize(
    "name",
    ["panel-01.yaml", "panel-0.yaml", "panel--1.yaml", "panel-one.yaml", "panel-1-copy.yaml"],
)
@pytest.mark.parametrize("design", [False, True], ids=["paper", "plan"])
def test_a_run_asks_nobody_where_the_authors_panel_has_another_name(
    request, capsys, name: str, design: bool, options: tuple[str, ...]
) -> None:
    """It made the engine's own panel, and would have sent the paper to the models for it."""
    root = request.getfixturevalue("planned" if design else "read_once")
    models(root)
    named(root, name, design=design)
    which = ("--design", *options) if design else options
    why = refused(root, capsys, *which, "--run", "--dry-run")
    assert f"{name} is not read" in why and "nothing is sent" in why
    assert "panel-1.yaml" in why


def test_a_run_goes_on_where_the_round_has_its_panel_too(read_once: Path, capsys) -> None:
    models(read_once)
    for name in ("panel-01.yaml", "panel-0.yaml", "panel-1-copy.yaml"):
        named(read_once, name, beside=True)
    capsys.readouterr()
    assert main(["review", str(read_once), "--run", "--dry-run", "--round", "1"]) == 0
    assert "statistics" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["panel-01.yaml", "panel-0.yaml", "panel--1.yaml"])
def test_who_reads_a_round_is_not_said_from_another_panel(
    read_once: Path, capsys, name: str
) -> None:
    """`review --panel` shows who a run would ask, so it stops where the run does."""
    named(read_once, name)
    why = refused(read_once, capsys, "--panel")
    assert name in why and "panel-1.yaml" in why
