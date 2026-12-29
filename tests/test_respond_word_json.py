"""`respond --word --json`: what became of the Word letter, for a program that shows it.

The object repeats what the command says in its sentences, which go to standard error as ever:
`_told` holds each run here to both, and `tests/held_json.py` to the schema.
"""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest
import yaml
from test_response_word import (  # noqa: E402
    BLANK,
    NEW,
    _held,
    _letter,
    _point,
    _reviewed_blind,
    _round,
    needs_pandoc,
)

from manuscript_guard.cli import main  # noqa: E402

NONE_FOUND = {"why": None, "draft": None, "unknown": [], "kept": [], "findings": []}


def _told(root: Path, capsys, *options: str) -> tuple[int, dict, str]:
    """The exit status, the object and the sentences of `respond --word --json`."""
    capsys.readouterr()
    status = main(["respond", str(root), "--word", "--json", *options])
    out, err = capsys.readouterr()
    said = json.loads(out)
    letter = said["letter"]
    assert said["ok"] is (status == 0)
    assert letter["written"] is (letter["why"] is None) is ("wrote " + _shown(root) in err)
    assert letter["written"] or letter["draft"] is None
    if letter["written"]:
        assert Path(letter["path"]).is_file()
    for one in (letter["draft"], *letter["unknown"], *(kept["says"] for kept in letter["kept"])):
        assert one is None or one in err
    for finding in letter["findings"]:
        assert finding["code"] and finding["message"][:40] in err
    return status, said, err


def _shown(root: Path) -> str:
    return _letter(root).relative_to(root).as_posix()


def _changed(letter: Path) -> bytes:
    """The letter as somebody's edit leaves it."""
    with zipfile.ZipFile(letter, "a") as held:
        held.writestr("word/a-co-author-s-edit.xml", "<x/>")
    return letter.read_bytes()


@needs_pandoc
@pytest.mark.parametrize("options", [[], ["--submission"]])
def test_a_letter_that_is_ready_is_told_with_its_place(
    project: Path, capsys, options: list[str]
) -> None:
    _round(project, _held("1.1", "Done."))
    status, said, _err = _told(project, capsys, *options)
    assert status == 0 and said["complete"]
    assert said["letter"] == {"path": os.path.abspath(_letter(project)), "written": True,
                              **NONE_FOUND}  # fmt: skip


def test_the_letter_is_told_with_word_alone(project: Path, capsys) -> None:
    """Without it no letter is written in Word, and the object is the one it was."""
    _round(project, _held("1.1", "Done."))
    capsys.readouterr()
    assert main(["respond", str(project), "--json"]) == 0
    assert "letter" not in json.loads(capsys.readouterr().out)


@needs_pandoc
@pytest.mark.parametrize(("second", "complete", "why"), [
    (_point("1.2"), False, "1 of 2 points is not answered yet"),
    (_point("1.2", "Changed."), False, "the check refuses 1 answer"),
    # The one reason `complete` does not know of: the check reads a file, and here an answer.
    (_held("1.2", BLANK[0]), True, "1 answer prints nothing"),
])  # fmt: skip
def test_a_draft_says_why_and_at_a_submission_it_is_not_written(
    project: Path, capsys, second: dict, complete: bool, why: str
) -> None:
    _round(project, _held("1.1", "Done."), second)
    _status, said, _err = _told(project, capsys)
    assert said["complete"] is complete
    assert said["letter"] == {"path": os.path.abspath(_letter(project)), "written": True,
                              **NONE_FOUND, "draft": why}  # fmt: skip

    status, said, err = _told(project, capsys, "--submission")
    assert status == 1 and said["complete"] is complete
    assert said["letter"] == {"path": os.path.abspath(_letter(project)), "written": False,
                              **NONE_FOUND, "why": why}  # fmt: skip
    assert f"{_shown(project)} was not written: {why}" in err
    assert not _letter(project).exists()


@needs_pandoc
def test_a_round_that_cannot_be_read_leaves_an_earlier_letter_and_says_it_is_not_this_one(
    project: Path, capsys
) -> None:
    """What stands at `path` is then the letter of another day: `written` alone says to open it."""
    _round(project, _held("1.1", "Done."))
    assert main(["respond", str(project), "--word"]) == 0
    note = project / "revision" / "round-1.yaml"
    note.write_text(note.read_text(encoding="utf-8").replace("round: 1", "round: one"),
                    encoding="utf-8")  # fmt: skip
    status, said, err = _told(project, capsys)
    assert status == 1 and not said["rounds"][0]["readable"]
    why = "revision/round-1.yaml cannot be read as a round"
    assert said["letter"] == {"path": os.path.abspath(_letter(project)), "written": False,
                              **NONE_FOUND, "why": why}  # fmt: skip
    assert why in err and _letter(project).is_file()


def test_with_no_round_the_letter_is_told_all_the_same(project: Path, capsys) -> None:
    """A program tells by the field an engine that says this from one that does not."""
    status, said, err = _told(project, capsys)
    assert status == 1 and said["rounds"] == []
    assert said["letter"] == {"path": os.path.abspath(_letter(project)), "written": False,
                              **NONE_FOUND, "why": "there are no revision rounds"}  # fmt: skip
    assert "no revision rounds. `manuscript-guard respond --open` starts one." in err


def test_without_pandoc_the_rounds_are_told_and_the_letter_says_why(
    project: Path, capsys, monkeypatch
) -> None:
    from manuscript_guard.build import document

    def missing() -> str:
        raise document.PandocMissing("pandoc is not here")

    monkeypatch.setattr(document, "pandoc", missing)
    _round(project, _held("1.1", "Done."))
    status, said, err = _told(project, capsys)
    assert status == 2 and said["counts"]["answered"] == 1 and said["complete"]
    assert said["letter"] == {"path": os.path.abspath(_letter(project)), "written": False,
                              **NONE_FOUND, "why": "pandoc is not here"}  # fmt: skip
    assert err.count("pandoc is not here") == 1


@needs_pandoc
def test_what_pandoc_is_not_given_is_told_as_why(project: Path, capsys) -> None:
    _round(project, _held("1.1", "![a plot](https://example.org/plot.png)"))
    status, said, err = _told(project, capsys)
    assert status == 2 and "https://example.org/plot.png" in said["letter"]["why"]
    assert said["letter"]["why"] in err


@needs_pandoc
def test_a_letter_somebody_changed_is_told_with_its_copy(project: Path, capsys) -> None:
    _round(project, _held("1.1", "Done."))
    assert main(["respond", str(project), "--word"]) == 0
    changed = _changed(_letter(project))
    status, said, _err = _told(project, capsys)
    assert status == 0
    (kept,) = said["letter"]["kept"]
    assert kept["file"] == os.path.abspath(_letter(project)) == said["letter"]["path"]
    assert Path(kept["copy"]).read_bytes() == changed and kept["copy"] != kept["file"]
    assert (kept["known"], kept["importable"], kept["force"]) == (True, False, False)
    # And one nobody changed is not kept.
    assert _told(project, capsys)[1]["letter"]["kept"] == []


@needs_pandoc
@pytest.mark.parametrize("stopped", ["not ready", "pandoc"])
def test_the_copy_is_told_where_no_letter_takes_its_place(
    project: Path, capsys, monkeypatch, stopped: str
) -> None:
    """The copy is made first, whatever then stops the letter: taken away at a submission, or
    pandoc failing as it writes the new one."""
    from manuscript_guard.build import pandoc_run

    _round(project, _held("1.1", "Done."), _held("1.2", BLANK[0]))
    assert main(["respond", str(project), "--word"]) == 0
    changed = _changed(_letter(project))
    if stopped == "pandoc":
        run = pandoc_run.run

        def failing(command, **more):
            if "--standalone" in command:
                command = [command[0], "--no-such-option"]
            return run(command, **more)

        monkeypatch.setattr(pandoc_run, "run", failing)
    options = [] if stopped == "pandoc" else ["--submission"]
    status, said, _err = _told(project, capsys, *options)
    assert status == (2 if stopped == "pandoc" else 1) and not said["letter"]["written"]
    (kept,) = said["letter"]["kept"]
    assert Path(kept["copy"]).read_bytes() == changed


@needs_pandoc
def test_a_name_under_blind_review_is_told_as_a_finding(project: Path, capsys) -> None:
    """The exit status is 1 with every point answered, and the finding is what says why."""
    _reviewed_blind(project)
    _round(project, _held("1.1", "Ada Example read each report again."))
    status, said, _err = _told(project, capsys)
    assert status == 1 and said["complete"] and said["letter"]["written"]
    (found,) = said["letter"]["findings"]
    assert found["severity"] == "fail" and "Ada Example" in found["message"]

    status, said, err = _told(project, capsys, "--submission")
    assert status == 1 and said["complete"] and not said["letter"]["written"]
    assert [one["code"] for one in said["letter"]["findings"]] == [found["code"]]
    assert f"was not written: {said['letter']['why']}" in err
    assert not _letter(project).exists()


def test_a_code_of_the_letter_s_that_no_front_end_knows_is_noticed() -> None:
    from held_json import unlisted

    said = {"rounds": [], "findings": [], "letter": {"findings": [{"code": "no-such-code"}]}}
    assert unlisted(said) == ["no-such-code"] and unlisted({**said, "letter": None}) == []


@needs_pandoc
def test_a_work_the_library_lacks_is_told_by_its_key(project: Path, capsys) -> None:
    _round(project, _held("1.1", "By others [@nobody1999; @anon1998]."))
    status, said, _err = _told(project, capsys)
    assert status == 0 and said["letter"]["unknown"] == ["anon1998", "nobody1999"]


@needs_pandoc
def test_the_place_is_the_build_folder_s_own_whatever_its_name(project: Path, capsys) -> None:
    paper = project / "paper.yaml"
    held = yaml.safe_load(paper.read_text(encoding="utf-8"))
    held["paths"] = {**held.get("paths", {}), "build": "made/here"}
    paper.write_text(yaml.safe_dump(held, sort_keys=False), encoding="utf-8")
    _round(project, _held("1.1", "Done."))
    capsys.readouterr()
    assert main(["respond", str(project), "--word", "--json"]) == 0
    letter = json.loads(capsys.readouterr().out)["letter"]
    assert letter["written"] and Path(letter["path"]).is_file()
    assert Path(letter["path"]) == (project / "made" / "here" / _letter(project).name).absolute()


@needs_pandoc
@pytest.mark.parametrize("answer", ["Done.", "", BLANK[0], "Ada Example did it.",
                                    "By others [@nobody1999].",
                                    "![a plot](https://example.org/plot.png)"])  # fmt: skip
@pytest.mark.parametrize("options", [[], ["--submission"]])
def test_the_sentences_are_the_ones_said_without_json(
    project: Path, capsys, answer: str, options: list[str]
) -> None:
    _reviewed_blind(project)
    _round(project, _point("1.1", answer, changed=[{"kind": "text", "quote": NEW}]))
    capsys.readouterr()
    status = main(["respond", str(project), "--word", *options])
    out, err = capsys.readouterr()
    assert _told(project, capsys, *options)[::2] == (status, out + err)
