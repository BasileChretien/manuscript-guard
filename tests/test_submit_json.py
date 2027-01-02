"""`submit --json` (`submit_told.py`): what a submission pack holds, what is not in it and why,
what a person has still to do, and why no pack was made. Every other `submit` of the suite is held
to its schema and to the sentences it printed by tests/held_json.py, those that need LaTeX among
them."""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import build_runs
import pytest
import yaml
from build_runs import add, main_text
from held_json import held, submit_tells_the_same, validator
from test_audit_places import word_document

from manuscript_guard import build_told, submit_told
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.serve import capabilities

pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

Said = tuple[int, dict[str, Any], str]


@pytest.fixture
def submit(project: Path, capsys: pytest.CaptureFixture[str]) -> Callable[..., Said]:
    """`submit --json` run on the project: its exit, the one object it printed on standard output,
    and what it said on standard error."""

    def run(*options: str) -> Said:
        capsys.readouterr()
        code = main(["submit", str(project), *options, "--json"])
        out, err = capsys.readouterr()
        return code, held("submit", out), err

    return run


def _kinds(said: dict[str, Any]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for one in said["pack"]["files"]:
        found.setdefault(one["kind"], []).append(one["name"])
    return found


def _codes(said: dict[str, Any]) -> list[str]:
    return [one["code"] for one in said["before_sending"]]


def _round(project: Path, response: str) -> None:
    """A revision round with one point and its answer."""
    assert main(["respond", str(project), "--open"]) == 0
    path = project / "revision" / "round-1.yaml"
    note = yaml.safe_load(path.read_text(encoding="utf-8"))
    point = {"id": "1.1", "comment": "State the dose.", "response": response, "changed": []}
    note["reviewers"] = [{"id": "reviewer-1", "points": [point]}]
    path.write_text(yaml.safe_dump(note, sort_keys=False), encoding="utf-8")


@pandoc
def test_a_pack_is_said_file_by_file_with_what_is_left_to_do(
    project: Path, submit: Callable[..., Said]
) -> None:
    code, said, err = submit("--offline")
    assert code == 0 and said["ok"] and said["error"] is None, err
    assert said["stage"] == "submission" and said["mode"] == "offline"
    assert said["pack"]["folder"] == str(project / "build" / "submission")
    assert said["pack"]["checked"] and said["earlier_pack"] is None
    kinds = _kinds(said)
    assert kinds["manuscript"] == ["manuscript.docx"]
    assert kinds["supplement"] == ["supplementary.docx"]
    assert kinds["title-page"] == ["title-page.md"]
    assert "figures/forest.png" in kinds["figure"] and len(kinds["reporting"]) >= 2
    assert said["pack"]["files"][-1]["kind"] == "manifest"
    assert all(Path(one["path"]).is_file() for one in said["pack"]["files"])
    # The covering letter is a person's, and so is an author's approval.
    assert "covering-letter" in _codes(said) and "approval" in _codes(said)
    missing = [one["message"] for one in said["findings"] if one["code"] == "approval-missing"]
    assert missing and set(missing) <= {one["says"] for one in said["before_sending"]}


@pandoc
def test_what_is_not_in_the_pack_is_said_with_why(
    project: Path, submit: Callable[..., Said]
) -> None:
    build_runs.change(main_text(project), "# Abstract\n",
                      "# Abstract\n\nA level of $x^2$ was read.\n")  # fmt: skip
    _round(project, "")
    code, said, err = submit("--offline", "--skip-checks")
    assert code == 0, err
    assert not said["pack"]["checked"] and "unchecked" in _codes(said)
    gone = {one["kind"]: one["says"] for one in said["not_packed"]}
    assert gone["abstract"].startswith("abstract.txt is not written: ")
    # The round has no copy of what was sent, and its one point has no answer.
    assert "no marked-up copy is packed: round 1 kept no copy" in gone["marked-up"]
    assert "is not packed" in gone["response-letter"]
    assert _kinds(said)["response-letter"] == ["response-to-reviewers.md"]
    assert "abstract" not in _kinds(said) and "marked-up" not in _kinds(said)


@pandoc
def test_at_a_revision_the_marked_up_copy_is_one_of_its_files(
    project: Path, submit: Callable[..., Said]
) -> None:
    assert main(["build", str(project), "--offline"]) == 0
    paper = (project / "build" / "manuscript.docx").read_bytes()
    _round(project, "We state the dose.")
    kept = project / "revision" / "round-1" / "submitted"
    kept.mkdir(parents=True, exist_ok=True)
    (kept / "manuscript.docx").write_bytes(paper)
    (kept / "supplementary.docx").unlink(missing_ok=True)
    code, said, err = submit("--offline", "--skip-checks")
    assert code == 0, err
    assert _kinds(said)["marked-up"] == ["manuscript-marked-up.docx"]
    (gone,) = [one for one in said["not_packed"] if one["kind"] == "marked-up"]
    assert gone["says"].startswith("the supplement is not marked up")


@pandoc
def test_a_pack_not_made_leaves_the_earlier_one_and_says_where(
    project: Path, submit: Callable[..., Said]
) -> None:
    assert submit("--offline")[0] == 0
    add(main_text(project), "A stray 7.31 level.")
    code, said, err = submit("--offline")
    assert code == 1 and not said["ok"] and said["pack"] is None
    assert said["earlier_pack"] == str(project / "build" / "submission")
    error = said["error"]
    assert error["code"] == "checks-failing" and "is not assembled" in error["says"]
    assert [one["values"] for one in error["instead"]] == [{"skip_checks": True}]
    assert error["instead"][0]["says"] in err
    assert "unclassified-number" in {one["code"] for one in said["findings"]}


@pandoc
def test_what_the_checks_found_of_the_pack_before_is_not_said_of_the_one_made(
    project: Path, submit: Callable[..., Said]
) -> None:
    """The checks run before the pack is made, and read the one on disk: a pack just made was said
    to be of an earlier version. Where none is made, the one on disk is still that."""
    def found(said: dict[str, Any]) -> bool:
        return "pack-stale" in {one["code"] for one in said["findings"]}

    assert submit("--offline")[0] == 0
    build_runs.change(main_text(project), "reports", "records")
    code, said, _err = submit("--offline")  # no round of review has read the text
    assert code == 1 and found(said)
    code, said, err = submit("--offline", "--skip-checks")
    assert code == 0 and not found(said), err


def _word_file(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return word_document(path, [("Results", True), ("The rate rose over the year.", False)])


def _hidden(project: Path, _patch: pytest.MonkeyPatch) -> tuple[str, ...]:
    add(main_text(project), f"A word {build_runs.HIDDEN} here.")
    return ("--offline", "--skip-checks")


def _marked(project: Path, patch: pytest.MonkeyPatch) -> tuple[str, ...]:
    from manuscript_guard import markedup

    patch.setattr(markedup, "marked_up_of", lambda _path: "tracked")
    return ("--document", str(_word_file(project / "copy.docx")), "--skip-checks")


def _inside(project: Path, _patch: pytest.MonkeyPatch) -> tuple[str, ...]:
    paper = _word_file(project / "build" / "submission" / "manuscript.docx")
    _word_file(paper.with_name("supplementary.docx"))
    _word_file(project / "build" / "supplementary.docx")
    return ("--document", str(paper), "--skip-checks")


def _gone(project: Path, _patch: pytest.MonkeyPatch) -> tuple[str, ...]:
    return ("--document", str(project / "nowhere.docx"), "--skip-checks")


def _no_zotero(_project: Path, patch: pytest.MonkeyPatch) -> tuple[str, ...]:
    from manuscript_guard import cli
    from manuscript_guard.build.document import ZoteroNotReady

    def refused(*_args: Any, **_named: Any) -> None:
        raise ZoteroNotReady("Zotero is not running")

    patch.setattr(cli, "build_document", refused)
    return ()


@pandoc
@pytest.mark.parametrize(("prepare", "ended", "codes", "instead"), [
    (_hidden, 1, ("build", "hides-text"), []), (_marked, 1, ("document",), []),
    (_inside, 2, ("pack",), []), (_gone, 2, ("missing",), []),
    (_no_zotero, 2, ("zotero-not-ready",), [{"offline": True}]),
])  # fmt: skip
def test_each_way_no_pack_is_made_says_which(
    prepare: Callable[..., tuple[str, ...]], ended: int, codes: tuple[str, ...],
    instead: list[dict[str, Any]], project: Path, submit: Callable[..., Said],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    code, said, err = submit(*prepare(project, monkeypatch))
    assert code == ended and said["pack"] is None and not said["ok"], err
    assert said["error"]["code"] in codes, said["error"]
    assert [one["values"] for one in said["error"]["instead"]] == instead
    # A folder with no manifest in it is no pack of an earlier run.
    assert said["earlier_pack"] is None


def test_a_folder_that_is_no_project_is_said_as_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["submit", str(tmp_path), "--json"]) == 2
    out, err = capsys.readouterr()
    said = held("submit", out)
    assert said["stage"] is None and said["pack"] is None and said["findings"] == []
    assert said["error"]["code"] == "project" and said["error"]["says"] in err


@pandoc
def test_without_the_option_the_sentences_are_on_standard_output(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main(["submit", str(project), "--offline"]) == 0
    out, err = capsys.readouterr()
    assert "submission pack: " in out and "Still to write, where the journal takes one" in out
    assert "submission pack: " not in err and '"before_sending"' not in out


@pandoc
def test_the_steps_are_said_as_they_start(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard import streams
    from manuscript_guard.auditing import progress

    said: list[str] = []
    monkeypatch.setattr(streams, "in_a_job", lambda: True)
    monkeypatch.setattr(progress, "step", lambda key, *_counted: said.append(key))
    assert main(["submit", str(project), "--offline"]) == 0
    assert said == [one for one in submit_told.STEPS if one != "marked-up"]
    said.clear()
    _round(project, "We do.")
    said.clear()
    assert main(["submit", str(project), "--offline", "--skip-checks"]) == 0
    assert tuple(said) == submit_told.STEPS


@pandoc
def test_a_live_pack_says_that_its_citations_are_to_be_refreshed(
    project: Path, monkeypatch: pytest.MonkeyPatch, submit: Callable[..., Said]
) -> None:
    """`build` said it of the same document, and `submit`, whose document is the one that goes to
    the journal, said nothing. A paper that cites a work by its DOI is built offline, which it
    says."""
    code, said, err = submit()
    assert code == 0 and said["mode"] == "offline" and "doi:10.3389" in said["mode_why"], err
    assert "refresh-in-word" not in _codes(said)
    build_runs._live(project, monkeypatch)
    code, said, err = submit("--skip-checks")
    assert code == 0 and said["mode"] == "live" and said["mode_why"] is None, err
    (refresh,) = [one for one in said["before_sending"] if one["code"] == "refresh-in-word"]
    assert refresh["says"] == build_told.TO_REFRESH and refresh["says"] in err


# ------------------------------------------------------------------------- the schema, the rule


def test_the_fixed_lists_are_the_engine_s_and_each_is_described() -> None:
    parts = load_schema("submit")["$defs"]
    fields = {"file": "kind", "absent": "kind", "before": "code", "error": "code"}
    listed = {name: parts[name]["properties"][field] for name, field in fields.items()}
    assert {name: tuple(one["enum"]) for name, one in listed.items()} == {
        "file": submit_told.KINDS, "absent": submit_told.NOT_PACKED,
        "before": submit_told.BEFORE, "error": submit_told.ERRORS}  # fmt: skip
    for name in ("absent", "before", "error"):
        lost = [one for one in listed[name]["enum"] if one not in listed[name]["description"]]
        assert lost == [], name


def test_the_schema_is_the_command_s_and_refers_to_the_build_s_and_check_s() -> None:
    assert capabilities.OUTPUTS["submit"] == ("submit", "build", "check", "submit-made")
    text = json.dumps(load_schema("submit"))
    assert load_schema("submit")["$id"].endswith("/submit/1")
    assert f'"{load_schema("check")["$id"]}#/$defs/finding"' in text and '"severity"' not in text
    (command,) = [one for one in capabilities.document()["commands"] if one["name"] == "submit"]
    takes = validator("submit").__class__(command["arguments"])
    for one in (submit_told.TO_SEE_IT, build_told.OFFLINE_INSTEAD, build_told.WITHOUT_LATEX):
        assert takes.is_valid(one.values), one


def _least(folder: Path) -> tuple[dict[str, Any], str]:
    """The least a pack may say, and what `submit` prints of it."""
    manifest = folder / "MANIFEST.yaml"
    manifest.write_text("", encoding="utf-8")
    said = {
        "ok": True, "stage": "submission", "mode": "offline", "mode_why": None,
        "pack": {"folder": str(folder), "checked": True, "files": [
            {"name": manifest.name, "path": str(manifest), "kind": "manifest"}]},
        "earlier_pack": None, "emptied": False, "kept": [], "error": None, "counts": {},
        "findings": [],
        "not_packed": [{"kind": "abstract", "says": "abstract.txt is not written: no"}],
        "before_sending": [{"code": "covering-letter", "says": "Still to write."}],
    }  # fmt: skip
    printed = (f"submission pack: {folder}\n  {manifest.name}\n  abstract.txt is not written: no\n"
               "\nStill to write.\n")  # fmt: skip
    return said, printed


def test_a_field_added_lost_or_of_another_type_is_noticed(tmp_path: Path) -> None:
    said, _printed = _least(tmp_path)
    fits = validator("submit").is_valid
    assert fits(said)
    for where in ((), ("pack",), ("pack", "files", 0), ("not_packed", 0), ("before_sending", 0)):
        whole = copy.deepcopy(said)
        inside: Any = whole
        for part in where:
            inside = inside[part]
        for field in list(inside):
            was = inside[field]
            inside[field] = {"no": ["such"]}
            assert not fits(whole), (where, field)
            del inside[field]
            assert not fits(whole), (where, field)
            inside[field] = was
        assert fits(whole), where
        inside["surprise"] = 1
        assert not fits(whole), where
    # A pack that was not made and nothing said of why, and one made by a run that failed.
    assert not fits({**said, "pack": None}) and not fits({**said, "ok": False})


def test_the_rule_the_suite_is_held_to_notices_what_is_not_told(tmp_path: Path) -> None:
    said, printed = _least(tmp_path)
    submit_tells_the_same(said, printed)
    for wrong in ({"not_packed": []}, {"before_sending": [{"says": "Not printed."}]},
                  {"pack": None}, {"earlier_pack": str(tmp_path)}, {"emptied": True},
                  {"pack": {**said["pack"], "checked": False}}):  # fmt: skip
        with pytest.raises(AssertionError):
            submit_tells_the_same({**said, **wrong}, printed)
    (tmp_path / "title-page.md").write_text("", encoding="utf-8")
    with pytest.raises(AssertionError):
        submit_tells_the_same(said, printed)
