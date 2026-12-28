"""`bind --json`: each number nothing accounts for, what it could be bound to, and the text with
the bindings in it, for a program that shows them before they are written."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from manuscript_guard.cli import main

MAIN = "manuscript/main.md"


def _said(capsys, project: Path, *options: str) -> tuple[int, dict]:
    capsys.readouterr()
    status = main(["bind", str(project), "--json", *options])
    return status, json.loads(capsys.readouterr().out)


def _typed(project: Path) -> Path:
    """The example with a result typed that one value reads as, and one that several do, each
    where its binding stood."""
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    text = text.replace("{{results.ror.point}} (95% CI", "3.84 (95% CI", 1)
    text = text.replace("{{results.case.n_cases}} of these", "77 of these", 1)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_a_clean_paper_has_none(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    status, said = _said(capsys, project)
    assert status == 0 and said["ok"] and not said["applied"] and not said["pointers"]
    assert said["typed"] == said["files"] == []


def test_each_number_has_its_place_and_what_it_could_be(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _typed(project)
    before = path.read_bytes()
    status, said = _said(capsys, project)
    assert status == 1 and not said["ok"] and path.read_bytes() == before
    found = {one["text"]: one for one in said["typed"]}
    assert set(found) == {"3.84", "77"}
    lines = before.decode("utf-8").splitlines()
    for text, one in found.items():
        assert one["file"] == MAIN
        assert lines[one["line"] - 1][one["col"] - 1 : one["last_col"]] == text
    certain, several = found["3.84"], found["77"]
    assert certain["binding"] == "{{results.ror.point}}" and certain["taken"]
    assert certain["candidates"] == [
        {"key": "results.ror.point", "binding": "{{results.ror.point}}"}]  # fmt: skip
    assert several["binding"] is None and not several["taken"] and len(several["candidates"]) > 1

    # The text is the one `--apply` writes, the number with several answers left in it.
    (file,) = said["files"]
    assert (file["file"], file["digest"]) == (MAIN, hashlib.sha256(before).hexdigest())
    status, done = _said(capsys, project, "--apply")
    assert status == 1 and done["applied"] and not done["ok"], "one number is left"
    assert path.read_text(encoding="utf-8") == file["text"]
    assert (done["files"], done["typed"]) == (said["files"], said["typed"])
    assert "77 of these" in file["text"] and "{{results.ror.point}} (95% CI" in file["text"]


def test_only_chooses_what_the_text_holds(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Asked for without `--apply` as with it, so that what is shown is what is written."""
    path = _typed(project)
    more = "\n\nThe ratio was 3.84 again.\n"
    path.write_text(path.read_text(encoding="utf-8") + more, encoding="utf-8", newline="\n")
    _status, said = _said(capsys, project)
    first, last = (one for one in said["typed"] if one["text"] == "3.84")
    status, said = _said(capsys, project, "--only", f"{last['file']}:{last['line']}")
    assert status == 1
    taken = {one["line"]: one["taken"] for one in said["typed"] if one["text"] == "3.84"}
    assert taken == {first["line"]: False, last["line"]: True}
    (file,) = said["files"]
    assert file["text"].endswith("The ratio was {{results.ror.point}} again.\n")
    assert "3.84 (95% CI" in file["text"]


def test_a_line_chosen_once_for_each_of_its_numbers_is_written_once(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`typed` has an entry for each number, so a program that sends the line of each one a
    person ticks sends that of two numbers twice. Each was then replaced twice at one place, and
    left a binding cut in two."""
    path = _typed(project)
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\nWe saw 3.84 and then 3.84.\n", encoding="utf-8", newline="\n")
    _status, said = _said(capsys, project)
    last = max(one["line"] for one in said["typed"])
    ticked = [f"--only={one['file']}:{one['line']}" for one in said["typed"]
              if one["line"] == last]  # fmt: skip
    assert len(ticked) == 2 and len(set(ticked)) == 1
    _status, said = _said(capsys, project, *ticked)
    (file,) = said["files"]
    written = "\nWe saw {{results.ror.point}} and then {{results.ror.point}}.\n"
    assert file["text"].endswith(written), file["text"][-120:]
    assert [one["taken"] for one in said["typed"] if one["line"] == last] == [True, True]
    _said(capsys, project, "--apply", *ticked)
    assert path.read_text(encoding="utf-8").endswith(written)


def test_a_place_with_no_number_prints_no_object(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main(["bind", str(project), "--json", "--only", f"{MAIN}:1"]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "nothing to bind at" in printed.err


def test_the_typed_pointers_are_said_the_same_way(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The example types some, in the main text and in its supplement: no fault, and exit 0."""
    status, said = _said(capsys, project, "--pointers")
    assert status == 0 and said["ok"] and said["pointers"] and said["typed"]
    assert all(one["taken"] and one["binding"] for one in said["typed"])
    before = {one["file"]: (project / one["file"]).read_bytes() for one in said["files"]}
    assert {one["file"]: one["digest"] for one in said["files"]} == {
        name: hashlib.sha256(data).hexdigest() for name, data in before.items()}  # fmt: skip
    assert _said(capsys, project, "--pointers", "--apply")[0] == 0
    for one in said["files"]:
        assert (project / one["file"]).read_text(encoding="utf-8") == one["text"]


def test_a_latex_number_is_given_its_latex_binding(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    twin = Path(__file__).parent / "data" / "latex" / "manuscript"
    shutil.rmtree(project / "manuscript")
    shutil.copytree(twin, project / "manuscript")
    path = project / "manuscript" / "main.tex"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace(r"\mg{results.ror.point}", "3.84", 1), encoding="utf-8")
    _status, said = _said(capsys, project)
    (one,) = [one for one in said["typed"] if one["text"] == "3.84"]
    assert (one["file"], one["binding"]) == ("manuscript/main.tex", r"\mg{results.ror.point}")
    line = path.read_text(encoding="utf-8").split("\n")[one["line"] - 1]
    assert line[one["col"] - 1 : one["last_col"]] == "3.84"
    (file,) = said["files"]
    assert file["text"] == text


def test_a_line_saved_while_it_runs_gives_no_text(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from test_text_files import first, save

    from manuscript_guard import binding

    path = _typed(project)
    first(binding, "select", save(path), monkeypatch)
    capsys.readouterr()
    assert main(["bind", str(project), "--json"]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and f"{MAIN} changed while the command ran" in printed.err
