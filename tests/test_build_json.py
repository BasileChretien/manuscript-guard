"""`build --json` (`build_told.py`): what a build did, for a program to read. Each way a build
ends (tests/build_runs.py) says what it made, whether it may be sent and why not, and why it
stopped; and prints what it printed before it had the option. The runs that need LaTeX are in
tests/test_latex_build.py, which CI runs where LaTeX is installed. Every other build of the suite
is held to the same rules by tests/held_json.py."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

import build_runs
import pytest
from build_runs import RUNS, Run
from held_json import held, tells_the_same, validator

from manuscript_guard import build_told, policy
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.serve import capabilities

pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
BY_NAME = {run.name: run for run in RUNS}
TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def _json(run: str | Run, project: Path, patch: pytest.MonkeyPatch, capsys: Any
          ) -> tuple[int, dict[str, Any], str]:  # fmt: skip
    """A run asked for `--json`: its exit, the one object on standard output, and standard
    error."""
    run = BY_NAME[run] if isinstance(run, str) else run
    code, out, err = build_runs.said_of(run, project, patch, capsys, "--json")
    return code, held("build", out), err


@pytest.mark.parametrize("run", [run for run in RUNS if not run.latex], ids=lambda run: run.name)
def test_a_build_says_what_it_did_and_prints_what_it_did_before(
    run: Run, project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    build_runs.holds(run, project, monkeypatch, capsys)


def test_the_marked_up_copy_is_not_offered_where_no_project_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Given `--marked-up` as well, that build would be refused too. The refusal itself is the one
    a project gets."""
    assert main(["build", str(tmp_path), "--since", "x.docx", "--json"]) == 2
    out, err = capsys.readouterr()
    error = held("build", out)["error"]
    assert error["code"] == "options" and "go with --marked-up" in error["says"]
    assert error["instead"] == [] and error["says"] in err


# --------------------------------------------------------------------------- the option itself


def test_json_puts_one_object_on_standard_output_and_the_sentences_on_standard_error(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """In the order they were printed in, so that a person who reads the run sees the same."""
    run = BY_NAME["unchecked"]
    code, said, err = _json(run, project, monkeypatch, capsys)
    assert code == 0 and said["ok"] and not said["sendable"]
    assert build_runs.plain(err, project).splitlines() == build_runs.before(run)["out"]
    assert said["stage"] in policy.STAGES and said["counts"]
    assert [one["path"] for one in said["built"]] == [
        str(project / "build" / name) for name in ("manuscript.UNCHECKED.docx",
                                                   "supplementary.docx")]  # fmt: skip
    # A supplement is under its one name whatever the checks said, so the object says it.
    assert [one["checked"] for one in said["built"]] == [False, False]
    assert {one["format"] for one in said["built"]} == {"docx"}


def test_the_findings_are_those_of_check_and_those_of_the_document(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """In `check --json`'s shape, with its keys, so that one view shows them, none twice and no
    count added to itself; and with what the build found of the document after them."""
    build_runs.add(build_runs.main_text(project), f"A stray 7.31 {build_runs.HIDDEN} level.")
    main(["check", str(project), "--json"])
    checked = json.loads(capsys.readouterr().out)
    run = Run("", build_runs.UNCHECKED, 1, build_runs.Then())
    code, said, _err = _json(run, project, monkeypatch, capsys)
    assert code == 1
    assert [one["code"] for one in said["not_sendable"]] == ["unchecked", "hides-text"]
    more = [one for one in said["findings"] if one not in checked["findings"]]
    assert [one for one in said["findings"] if one not in more] == checked["findings"]
    assert {one["code"] for one in more} == {"document-hides-text"}
    assert any("7.31" in str(one["context"]) for one in checked["findings"])
    assert checked["counts"].items() <= said["counts"].items()


@pytest.mark.parametrize("name", ["refused by the checks", "no project"])
def test_a_build_that_stops_prints_the_object_and_says_why_on_standard_error(
    name: str, project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exit 1 and exit 2, the second an error that `main` says once the build has ended."""
    run = BY_NAME[name]
    code, said, err = _json(run, project, monkeypatch, capsys)
    assert code == run.exit and said["error"]["says"] in err
    assert not said["built"] and not said["sendable"] and not said["ok"]
    if name == "no project":
        assert said["stage"] is None and said["counts"] == {} and said["findings"] == []


def test_an_error_of_the_engine_s_own_is_said_as_one(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard import cli

    def broken(*args: Any, **named: Any) -> None:
        raise ZeroDivisionError("a fault")

    monkeypatch.setattr(cli, "build_document", broken)
    monkeypatch.setenv("MANUSCRIPT_GUARD_DEBUG", "")
    monkeypatch.setenv("CI", "true")  # so that nothing is recorded on the machine
    code, said, err = _json("checked", project, monkeypatch, capsys)
    assert code == 2 and said["error"]["code"] == "unexpected"
    assert said["error"]["says"] == "ZeroDivisionError: a fault" and "a fault" in err
    assert said["findings"], "what the checks found is there all the same"


def test_a_key_in_the_text_is_withheld_as_check_withholds_it(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    build_runs.add(build_runs.main_text(project), f"Codes were matched \\textit{{{TOKEN}}} only.")
    code, said, _err = _json(Run("", build_runs.UNCHECKED, 1, build_runs.Then()), project,
                             monkeypatch, capsys)  # fmt: skip
    assert code == 1 and said["error"]["code"] == "misread"
    assert "\\textit{" in said["error"]["says"]
    assert TOKEN not in json.dumps(said) and TOKEN[4:] not in json.dumps(said)


def test_a_file_named_and_then_gone_is_not_named(tmp_path: Path) -> None:
    with build_told.recording() as told:
        for name in ("kept.docx", "gone.docx"):
            (tmp_path / name).write_text(name, encoding="utf-8")
            build_told.made(tmp_path / name, build_told.MANUSCRIPT)
        (tmp_path / "gone.docx").unlink()
        build_told.not_to_send(build_told.UNCHECKED, "kept.docx gone.docx")
        print("kept.docx gone.docx")
        told.status = 0
        assert [Path(one["path"]).name for one in build_told.document(told)["built"]] == [
            "kept.docx"]  # fmt: skip


def test_what_is_told_outside_a_build_goes_nowhere() -> None:
    """`submit` and `checker build` run the same functions."""
    build_told.made(Path("x.docx"), build_told.MANUSCRIPT)
    with build_told.recording() as told:
        assert not told.made and not told.against
        build_told.stopped(build_told.BUILD, "nothing was made")
        told.status = 2
    assert build_told.document(told)["error"]["says"] == "nothing was made"


# ------------------------------------------------------------------------- the schema, the rule


def test_the_fixed_lists_are_the_engine_s_and_each_is_met_by_a_run() -> None:
    schema = load_schema("build")
    kinds, against, before, errors = (
        schema["$defs"][name]["properties"][field]["enum"] for name, field in
        (("file", "kind"), ("against", "code"), ("before", "code"), ("error", "code")))  # fmt: skip
    assert tuple(kinds) == build_told.KINDS and tuple(against) == build_told.REASONS
    assert tuple(before) == build_told.BEFORE and tuple(errors) == build_told.ERRORS
    met = [run.then for run in RUNS]
    assert {kind for then in met for kind in then.built.split()} == set(kinds)
    assert {code for then in met for code in then.against.split()} == set(against)
    # `test_code_links.py` has a repository; and the engine's own fault is above.
    assert {code for then in met for code in then.before.split()} == {*before} - {
        build_told.OPEN_REPOSITORY}  # fmt: skip
    # `test_confidential_json.py` has a marked folder.
    assert {then.error for then in met} - {None} == {*errors} - {
        build_told.UNEXPECTED, build_told.IN_CONFIDENCE}  # fmt: skip


def test_the_schema_is_the_command_s_and_refers_to_check_s_for_a_finding() -> None:
    assert capabilities.OUTPUTS["build"] == ("build", "check")
    text = json.dumps(load_schema("build"))
    assert load_schema("build")["$id"].endswith("/build/1")
    assert f'"{load_schema("check")["$id"]}#/$defs/finding"' in text and '"severity"' not in text


def test_each_instead_is_of_an_argument_build_takes() -> None:
    (command,) = [one for one in capabilities.document()["commands"] if one["name"] == "build"]
    takes = validator("build").__class__(command["arguments"])
    given = [run.then.instead for run in RUNS if run.then.instead]
    assert given and all(takes.is_valid(one) for one in given)
    assert not takes.is_valid({"nothing_such": True})


def test_a_field_added_lost_or_of_another_type_is_noticed(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _code, said, _err = _json("live, and Zotero is not there", project, monkeypatch, capsys)
    said = {**said, "built": [{"path": "x.docx", "kind": "manuscript", "format": "docx",
                               "checked": True}],
            "before_sending": [{"code": "refresh-in-word", "says": "Refresh."}]}  # fmt: skip
    fits = validator("build").is_valid
    assert fits(said) and said["findings"]

    def changed(where: tuple[Any, ...], field: str, *value: Any) -> Any:
        wrong = copy.deepcopy(said)
        inside = wrong
        for part in where:
            inside = inside[part]
        if value:
            inside[field] = value[0]
        else:
            del inside[field]
        return wrong

    for where in ((), ("built", 0), ("not_sendable", 0), ("before_sending", 0), ("error",),
                  ("error", "instead", 0)):  # fmt: skip
        inside = said
        for part in where:
            inside = inside[part]
        assert not fits(changed(where, "surprise", 1)), where
        for field in list(inside):
            assert not fits(changed(where, field, {"no": ["such"]})), (where, field)
            assert not fits(changed(where, field)), (where, field)
    # Sendable with a reason not to be, and not with none, are both no build's.
    assert not fits({**said, "sendable": True}) and not fits({**said, "not_sendable": []})


@pytest.mark.parametrize("printed", [
    "The document holds text its reader does not see: do not send it.",
    "Fix them and rebuild before sending it anywhere.",
    "manuscript-guard: the supplement did not build: no",
])  # fmt: skip
def test_the_rule_the_suite_is_held_to_fails_a_paper_said_sendable_that_is_not(
    printed: str, tmp_path: Path
) -> None:
    paper = tmp_path / "manuscript.docx"
    paper.write_text("", encoding="utf-8")
    said = {"ok": True, "sendable": True, "not_sendable": [], "before_sending": [], "error": None,
            "built": [{"path": str(paper)}], "kept": [], "findings": []}  # fmt: skip
    tells_the_same(said, f"built {paper}")
    with pytest.raises(AssertionError):
        tells_the_same(said, f"built {paper}\n{printed}")
    with pytest.raises(AssertionError):
        tells_the_same({**said, "findings": [{"severity": "fail"}]}, f"built {paper}")
    against = {**said, "sendable": False, "not_sendable": [{"code": "unchecked", "says": printed}]}
    tells_the_same(against, f"built {paper}\n{printed}")
    with pytest.raises(AssertionError):
        tells_the_same(against, f"built {paper}")
    with pytest.raises(AssertionError):
        tells_the_same({**against, "built": []}, f"built {paper} (offline)\n{printed}")
    for line in (f"wrote {paper} (2 kB)", f"wrote {paper}", f"the LaTeX source: {tmp_path}",
                 "marked up build/manuscript.docx against sent.docx: 1 change"):  # fmt: skip
        with pytest.raises(AssertionError, match="made, and not told"):
            tells_the_same({**against, "built": []}, f"{line}\n{printed}")
    with pytest.raises(AssertionError):
        tells_the_same({**said, "built": [{"path": str(tmp_path / "other.docx")}]}, "other.docx")
    # A copy of a file someone changed, printed and not told, or told and not printed.
    copy = f"kept {paper.name}: it had changed"
    told = {**said, "kept": [{"copy": str(paper), "says": copy}]}
    tells_the_same(told, f"{copy}\nbuilt {paper}")
    for one, line in ((said, f"{copy}\nbuilt {paper}"), (told, f"built {paper}")):
        with pytest.raises(AssertionError):
            tells_the_same(one, line)
