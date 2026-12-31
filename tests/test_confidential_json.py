"""`build`, `submit` and `package` with `--json` where a folder is marked as somebody else's paper:
each prints its one object there too, as docs/serve.md promises of every exit, and the object
says no more of the paper than the sentence beside it does.

The refusals of `cli.main` come before a command starts, so what a command prints of itself says
nothing of them: a front end had exit status 2 and nothing to read.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from held_json import held

from manuscript_guard import build_told, cli, confidential, package_told
from manuscript_guard.confidential import MARK

ROOT = Path(__file__).resolve().parent.parent
WORD = "zorvexin"
#: The commands that promise an object on every exit, and the schema of each one's.
SCHEMAS = {"build": "build", "submit": "submit", "package": "packaging"}
LINES = {
    "build": ["build", "--offline"], "build of a copy": ["build", "--annotated"],
    "submit": ["submit", "--offline"], "package": ["package"], "listing": ["package", "--dry-run"],
}  # fmt: skip


@pytest.fixture
def theirs(tmp_path: Path) -> Path:
    """A marked folder, with an invented word in its paper and in the name of the file."""
    folder = tmp_path / "a paper"
    folder.mkdir()
    (folder / MARK).write_bytes(b"")
    (folder / f"{WORD}.md").write_bytes(f"# {WORD} and falls\n\nOf 120 adults, 60.\n".encode())
    return folder


@pytest.fixture(params=["a person", "an agent"])
def reader(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    if request.param == "an agent":
        monkeypatch.setenv("CLAUDECODE", "1")
    return request.param


def _asked(line: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, Any, str]:
    """A command asked for `--json`: its exit status, its one object, and standard error."""
    status = cli.main([*line, "--json"])
    out, err = capsys.readouterr()
    assert WORD not in out + err
    return status, held(SCHEMAS[line[0]], out), err


def _says_nothing_else(said: dict[str, Any]) -> None:
    """An object that holds why the command did not start, and nothing found or made."""
    kept = {"ok", "error", "not_sendable", "dry_run"}
    assert said["ok"] is False
    assert {name: value for name, value in said.items() if name not in kept and value} == {}, said


def test_the_commands_are_those_the_page_promises_an_object_of() -> None:
    page = (ROOT / "docs" / "serve.md").read_text(encoding="utf-8")
    promised = re.findall(r"`([a-z-]+) --json` prints one object on every exit", page)
    assert sorted(promised) == sorted(SCHEMAS)
    # Their refusal before they start is always for the mark: none is refused for LaTeX.
    assert not set(SCHEMAS) & set(cli._MARKDOWN_COMMANDS)


@pytest.mark.parametrize("name", LINES)
def test_one_in_a_marked_folder_prints_its_object(
    name: str, theirs: Path, reader: str, capsys: pytest.CaptureFixture[str]
) -> None:
    status, said, err = _asked([*LINES[name], str(theirs)], capsys)
    assert status == 2 and said["error"]["code"] == "in-confidence"
    assert said["error"]["instead"] == []
    # The sentence is said once, as it is without `--json`, and the object repeats it.
    assert err.splitlines() == [f"manuscript-guard: {said['error']['says']}"]
    assert str(theirs) in err and "is marked as somebody else's paper" in err
    assert ("goes to a model" in err) == (reader == "an agent")
    _says_nothing_else(said)
    assert list(theirs.iterdir()) == [theirs / MARK, theirs / f"{WORD}.md"]


@pytest.mark.parametrize("name", LINES)
def test_without_json_it_prints_the_sentence_alone(
    name: str, theirs: Path, reader: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main([*LINES[name], str(theirs)]) == 2
    out, err = capsys.readouterr()
    assert out == "" and len(err.splitlines()) == 1 and "somebody else's paper" in err


def test_a_paper_of_one_s_own_written_into_a_marked_folder_prints_its_object(
    project: Path, theirs: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The mark is looked for from each path a command is given, and not only where it works."""
    line = ["build", str(project), "--offline", "-o", str(theirs / "ours.docx")]
    status, said, _err = _asked(line, capsys)
    assert status == 2 and said["error"]["code"] == "in-confidence"
    _says_nothing_else(said)


@pytest.mark.parametrize("name", ["build", "submit"])
def test_one_that_comes_to_a_marked_folder_midway_prints_its_object(
    name: str, project: Path, theirs: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """An agent's build of a paper of one's own, with a marked folder moved into it: it starts, and
    stops at the first file of the folder it would open."""
    theirs.rename(project / "manuscript" / "a paper")
    monkeypatch.setenv("CLAUDECODE", "1")
    status, said, err = _asked([*LINES[name], str(project)], capsys)
    assert status == 2 and said["error"]["code"] == "in-confidence"
    assert f"{name} stopped: {said['error']['says']}" in err
    assert said["ok"] is False and not said.get("built") and not said.get("pack")


def test_a_package_that_comes_to_one_midway_prints_its_object(
    project: Path, theirs: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setattr("manuscript_guard.cli_build.load_project",
                        lambda _path: (theirs / f"{WORD}.md").read_text(encoding="utf-8"))
    status, said, err = _asked(["package", str(project)], capsys)
    assert status == 2 and said["error"]["code"] == "in-confidence" and not said["written"]
    assert f"package stopped: {said['error']['says']}" in err


@pytest.mark.parametrize("told", [build_told, package_told], ids=["build", "package"])
def test_the_reason_is_one_a_front_end_is_told_of(told: Any) -> None:
    assert told.IN_CONFIDENCE == "in-confidence" and told.IN_CONFIDENCE in told.ERRORS


def test_a_stop_for_the_mark_is_never_the_project_s_fault(theirs: Path) -> None:
    """The object says why in its own word: `project` would send the person to `paper.yaml`."""
    found = confidential.marked(theirs)
    assert found is not None
    with build_told.recording() as told:
        build_told.raised(confidential.Confidential(found))
    assert told.error is not None and told.error[0] == "in-confidence"
    assert json.loads(build_told.as_json(told))["error"]["says"] == told.error[1]
