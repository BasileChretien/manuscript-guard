"""`checklist --item`: the answer to one item of a reporting guideline, written in the paper's file.

The file is the authors', with remarks of their own among the answers. So each test holds one of
three things: the answer is in the file, and `check` says nothing of it; no other line is changed;
or nothing is written, and why is said.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_checklist_told import ANSWERS, LIST, answer, edited, files_of, names, only

from manuscript_guard import checklist_answer
from manuscript_guard.cli import main

#: Words of the example's Results, which address its item 7 today, and a sentence of its Methods.
RESULTS = "Reporting of hepatic injury was disproportionate for example-drug"
METHODS = "Confidence intervals were derived from the standard error of the log odds ratio"


def write(capsys: pytest.CaptureFixture[str], root: Path, item: str, *more: str) -> dict[str, Any]:
    """What `checklist --item --json` says once it has written, held to its schema."""
    capsys.readouterr()
    assert main(["checklist", "--path", str(root), "--item", item, *more, "--json"]) == 0, (
        capsys.readouterr().err)  # fmt: skip
    return json.loads(capsys.readouterr().out)


def refused(capsys: pytest.CaptureFixture[str], root: Path, *more: str) -> str:
    """Why the line is refused, with nothing written."""
    before = files_of(root)
    capsys.readouterr()
    assert main(["checklist", "--path", str(root), *more]) == 2
    said = capsys.readouterr()
    assert files_of(root) == before, "nothing is written"
    assert said.out == ""
    return said.err


def item_of(said: dict[str, Any]) -> dict[str, Any]:
    (one,) = only(said)["items"]
    return one


def row(root: Path, item: str) -> dict[str, Any]:
    kept = yaml.safe_load((root / ANSWERS).read_text(encoding="utf-8"))
    (one,) = [one for one in kept["items"] if one["id"] == item]
    return one


def lines_but(root: Path, item: str) -> list[str]:
    """The lines of the file but those of the item's row, whose remarks are among them."""
    kept, inside = [], False
    for line in (root / ANSWERS).read_text(encoding="utf-8").splitlines():
        if line.startswith("  - id:"):
            inside = line == f"  - id: '{item}'"
        if not inside or line.lstrip().startswith("#"):
            kept.append(line)
    return kept


def remarks(root: Path) -> None:
    """The example's file with remarks of the authors' before, in and after item 4."""
    path = root / ANSWERS
    text = path.read_text(encoding="utf-8")
    old = "  - id: '4'\n    where: Methods\n"
    assert text.count(old) == 1
    path.write_text(text.replace(
        old, "  # Ada answers these two.\n  - id: '4'\n    # Methods, second paragraph\n"
        "    where: Methods   # not the supplement\n"), "utf-8")  # fmt: skip


# ----------------------------------------------------------------------- what is written


def test_the_words_that_address_an_item_are_written_with_where_they_stand(
    project: Path, capsys
) -> None:
    remarks(project)
    before = lines_but(project, "4")
    said = write(capsys, project, "4", "--quote", "  " + RESULTS.replace(" was ", "\n  was ") + " ")
    assert row(project, "4") == {
        "id": "4", "where": "Results", "quote": RESULTS, "note": "Measure of association"}
    assert lines_but(project, "4") == before
    one = item_of(said)
    assert (one["state"], one["where"], one["quote"], one["findings"]) == (
        "answered", "Results", RESULTS, [])  # fmt: skip
    assert said["written"] == {"changed": True, "instead": {
        "where": "Methods", "quote": METHODS, "not_applicable": None}}  # fmt: skip


def test_the_answer_it_has_is_not_written_again(project: Path, capsys) -> None:
    before = files_of(project)
    said = write(capsys, project, "4", "--quote", METHODS)
    assert said["written"] == {"changed": False, "instead": None}
    assert files_of(project) == before
    assert main(["checklist", "--path", str(project), "--item", "4", "--quote", METHODS]) == 0
    assert "has this answer to DEMO-OBS 4 already" in capsys.readouterr().out


def test_an_answer_goes_from_words_to_a_reason_to_none_and_back(project: Path, capsys) -> None:
    remarks(project)
    path = project / ANSWERS
    path.write_text(path.read_text("utf-8").replace("   # not the supplement", ""), "utf-8")
    before = lines_but(project, "4")
    note = {"id": "4", "note": "Measure of association"}
    why = "no measure of association is given: the study counts reports"
    said = write(capsys, project, "4", "--not-applicable", f" {why}\n")
    assert row(project, "4") == {**note, "not_applicable": why}
    assert (item_of(said)["state"], item_of(said)["findings"]) == ("excluded", [])
    said = write(capsys, project, "4", "--take-back")
    assert row(project, "4") == {**note, "where": "", "quote": ""}
    assert item_of(said)["state"] == "unanswered"
    assert said["written"]["instead"] == {"where": None, "quote": None, "not_applicable": why}
    assert "no answer to take back" in refused(capsys, project, "--item", "4", "--take-back")
    said = write(capsys, project, "4", "--quote", METHODS)
    assert row(project, "4") == {**note, "where": "Methods", "quote": METHODS}
    assert (item_of(said)["state"], said["written"]["instead"]) == ("answered", None)
    assert lines_but(project, "4") == before


@pytest.mark.parametrize(("typed", "given"), [
    (f"where: Methods   # not the supplement\n    quote: {METHODS}\n",
     ("--not-applicable", "no measure of association is given in this one")),
    (f"where: Methods\n        # not the supplement\n    quote: {METHODS}\n",
     ("--not-applicable", "no measure of association is given in this one")),
    ("not_applicable: no measure of association is given   # agreed with Ada\n",
     ("--quote", METHODS)),
    ("not_applicable: no measure of association is given   # agreed with Ada\n", ("--take-back",)),
])  # fmt: skip
def test_a_remark_beside_an_answer_that_would_go_is_not_taken_out_with_it(
    project: Path, capsys, typed: str, given: tuple[str, ...]
) -> None:
    """The first round on #1370: it was deleted, and nothing said so. Moved above, it stays."""
    path = project / ANSWERS
    text = path.read_text(encoding="utf-8")
    head = text[: text.index("  - id: '4'\n")] + "  - id: '4'\n    "
    path.write_text(head + typed, encoding="utf-8")
    line = (head + typed[: typed.index("#")]).count("\n") + 1
    assert f"a comment on line {line} of the file stands with the answer to take out" in refused(
        capsys, project, "--item", "4", *given)  # fmt: skip
    remark = typed[typed.index("#"):].partition("\n")[0]
    above = f"{remark}\n    " + typed.replace(remark, "")
    path.write_text(head + above, encoding="utf-8")
    write(capsys, project, "4", *given)
    assert f"    {remark}\n" in path.read_text(encoding="utf-8")


def test_the_terminal_says_what_was_written_and_what_it_took_the_place_of(
    project: Path, capsys
) -> None:
    line = ["checklist", "--path", str(project), "--item", "4"]
    capsys.readouterr()
    assert main([*line, "--quote", RESULTS]) == 0
    assert capsys.readouterr().out == (
        f"wrote the answer to DEMO-OBS 4 in {ANSWERS.as_posix()}, under Results, in place of: "
        f'"{METHODS}"\n')  # fmt: skip
    assert main([*line, "--take-back"]) == 0
    assert capsys.readouterr().out == (
        f'took the answer to DEMO-OBS 4 out of {ANSWERS.as_posix()}: "{RESULTS}"\n')


@pytest.mark.parametrize(("words", "where"), [
    ("Reports by drug group. Values are n (%)", "Table 1"),
    ("a disproportionality analysis of a synthetic spontaneous reporting database", "Title"),
    ("The case definition belongs here rather than in the Methods because it is a list",
     "Table S1. Code lists used to identify the outcome"),
])  # fmt: skip
def test_the_place_is_found_from_the_words(project: Path, capsys, words: str, where: str) -> None:
    """A table's caption, the paper's title, and a subsection of the supplement: the section whose
    own text has the words, and none of those it is part of."""
    one = item_of(write(capsys, project, "4", "--quote", words))
    assert (one["where"], one["state"], one["findings"]) == (where, "answered", [])


def test_words_that_run_on_into_a_subsection_are_the_section_s(project: Path, capsys) -> None:
    (project / "manuscript" / "main.md").write_text(
        "# Study\n\nBefore.\n\n## Methods\n\nReports were read by two of us.\n\n### Coding\n\n"
        "Terms were coded with a dictionary.\n", "utf-8")  # fmt: skip
    one = item_of(write(capsys, project, "4", "--quote",
                        "were read by two of us ... Terms were coded with"))  # fmt: skip
    assert (one["where"], one["state"]) == ("Methods", "answered")


def test_the_first_answer_makes_the_file_with_every_item(project: Path, capsys) -> None:
    (project / ANSWERS).unlink()
    said = write(capsys, project, "4", "--quote", METHODS)
    kept = yaml.safe_load((project / ANSWERS).read_text(encoding="utf-8"))
    assert [one["id"] for one in kept["items"]] == [str(at) for at in range(1, 11)]
    assert [one["id"] for one in kept["items"] if one.get("quote")] == ["4"]
    assert said["written"] == {"changed": True, "instead": None}


def test_an_item_the_file_does_not_have_is_added_after_the_others(project: Path, capsys) -> None:
    """As after a guideline is revised."""
    text = (project / ANSWERS).read_text(encoding="utf-8")
    edited(project / LIST, lambda d: d["items"].append(
        {"id": "11", "section": "Other", "topic": "Registration", "text": "Say where."}))
    write(capsys, project, "11", "--not-applicable", "no register takes such a study")
    assert (project / ANSWERS).read_text(encoding="utf-8").startswith(text.rstrip("\n"))
    assert row(project, "11") == {"id": "11", "note": "Registration",
                                  "not_applicable": "no register takes such a study"}  # fmt: skip


@pytest.mark.parametrize("mark", [b"", b"\xef\xbb\xbf"], ids=["no mark", "byte-order mark"])
def test_a_file_keeps_its_line_ends_and_its_mark(project: Path, capsys, mark: bytes) -> None:
    path = project / ANSWERS
    path.write_bytes(mark + path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    write(capsys, project, "4", "--quote", RESULTS)
    data = path.read_bytes()
    assert data.startswith(mark + b"schema:")
    assert data.count(b"\n") == data.count(b"\r\n")


# --------------------------------------------------------------- what is not, and why


@pytest.mark.parametrize(("line", "why"), [
    (("--item", "4", "--quote", "Intervals were taken from a table of ours"), "not in the paper"),
    (("--item", "4", "--quote", RESULTS, "--where", "Methods"), "they stand under 'Results'"),
    (("--item", "4", "--quote", "Intervals were taken from a table", "--where", "Methods"),
     "nor anywhere in the paper"),
    (("--item", "4", "--quote", RESULTS, "--where", "Appendix Q"), "they stand under 'Results'"),
    (("--item", "4", "--quote", "Confidence intervals"), "quote 4 words or more"),
    (("--item", "4", "--quote", " "), "quote 4 words or more"),
    (("--item", "4", "--not-applicable", "N/A"), "say why item 4 does not apply"),
    (("--item", "4", "--not-applicable", " "), "say why item 4 does not apply"),
    (("--item", "44", "--quote", RESULTS), "DEMO-OBS has no item 44; its items are 1, 2, 3"),
    (("--item", "44", "--json"), "no item 44 in DEMO-OBS"),
    (("STROBE", "--item", "4", "--quote", RESULTS), "manuscript-guard fetch STROBE"),
    (("--item", "4", "--quote", RESULTS, "--not-applicable", "it does not"), "has one answer"),
    (("--item", "4", "--quote", RESULTS, "--take-back"), "has one answer"),
    (("--item", "4", "--not-applicable", "it does not", "--where", "Methods"), "--where says"),
    (("--item", "4"), "--item takes one of these"),
    (("--item", "4", "--json", "--agreed", "0" * 64), "--item takes one of these"),
    (("--quote", RESULTS), "--quote goes with --item"),
    (("--json", "--agreed", "0" * 64), "--agreed goes with --item"),
])  # fmt: skip
def test_what_check_would_say_is_not_so_is_not_written(
    project: Path, capsys, line: tuple[str, ...], why: str
) -> None:
    assert why in refused(capsys, project, *line)


def test_words_in_two_places_are_not_guessed_at(project: Path, capsys) -> None:
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8").replace(
        "# Discussion\n", f"# Discussion\n\n{METHODS}.\n", 1), "utf-8")
    why = refused(capsys, project, "--item", "7", "--quote", METHODS)
    assert "these words stand under 'Methods' and 'Discussion': say which with `--where`" in why
    one = item_of(write(capsys, project, "7", "--quote", METHODS, "--where", "Discussion"))
    assert (one["where"], one["state"]) == ("Discussion", "answered")


def test_words_before_the_first_heading_have_no_place_an_answer_can_name(
    project: Path, capsys
) -> None:
    (project / "manuscript" / "main.md").write_text(
        "Reports were read by two of us.\n\n# Methods\n\nWords.\n", "utf-8")
    assert "before the first heading" in refused(
        capsys, project, "--item", "4", "--quote", "Reports were read by two of us")


def test_a_paper_with_several_guidelines_is_asked_which(project: Path, capsys) -> None:
    for folder in ("reporting", "profiles/reporting"):
        path = project / folder / "DEMO-OBS.yaml"
        (project / folder / "OTHER.yaml").write_bytes(path.read_bytes())
    names(project, "DEMO-OBS", "OTHER")
    line = ("--item", "4", "--quote", RESULTS)
    assert "which guideline the item is of: DEMO-OBS, OTHER" in refused(capsys, project, *line)
    write(capsys, project, "4", "--quote", RESULTS, "OTHER")
    assert row(project, "4")["quote"] == METHODS
    names(project)
    assert "no reporting guideline set in paper.yaml" in refused(capsys, project, *line)


def replaced(root: Path, old: str, new: str) -> None:
    path = root / ANSWERS
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), "utf-8")


_ROW_4 = f"""  - id: '4'
    where: Methods
    quote: {METHODS}
    note: Measure of association
"""


@pytest.mark.parametrize(("laid_out", "why"), [
    (f"  - {{id: '4', where: Methods, quote: {METHODS}}}\n", "written between braces"),
    (_ROW_4 * 2, "answered twice"),
    (_ROW_4.replace("Methods\n", "&place Methods\n", 1), "an anchor or an alias"),
    (_ROW_4.replace("where: Methods\n", "where: Methods\n    where: Methods\n"), "written twice"),
    (_ROW_4.replace("quote: ", "quote:\n      # from the second paragraph\n      "),
     "would go with them"),
    (_ROW_4.replace("where: Methods", "where: 4"), "is not of type"),
])  # fmt: skip
def test_a_row_laid_out_so_that_an_edit_could_lose_something_is_left_alone(
    project: Path, capsys, laid_out: str, why: str
) -> None:
    replaced(project, _ROW_4, laid_out)
    assert why in refused(capsys, project, "--item", "4", "--quote", RESULTS)


# ----------------------------------------------------- the answer the person was shown


def shown(capsys: pytest.CaptureFixture[str], root: Path, item: str) -> str:
    capsys.readouterr()
    assert main(["checklist", "--path", str(root), "--item", item, "--json"]) == 0
    return item_of(json.loads(capsys.readouterr().out))["fingerprint"]


def another_answer(root: Path) -> None:
    answer(root, 3, quote="are 95% confidence intervals, two-sided")


def another_item(root: Path) -> None:
    edited(root / LIST, lambda d: d["items"][3].update(text="Say which measure, and why."))


@pytest.mark.parametrize("change", [another_answer, another_item])
def test_nothing_is_written_over_what_the_person_was_not_shown(
    project: Path, capsys, change: Callable[[Path], None]
) -> None:
    agreed = shown(capsys, project, "4")
    change(project)
    line = ("--item", "4", "--quote", RESULTS, "--agreed")
    assert "has changed since it was shown" in refused(capsys, project, *line, agreed)
    write(capsys, project, *line[1:], shown(capsys, project, "4"))
    assert row(project, "4")["quote"] == RESULTS


def test_an_answer_to_another_item_changes_nothing_of_what_was_shown(
    project: Path, capsys
) -> None:
    agreed = shown(capsys, project, "4")
    write(capsys, project, "7", "--not-applicable", "no estimate is given")
    write(capsys, project, "4", "--quote", RESULTS, "--agreed", agreed)
    assert (row(project, "4")["quote"], "quote" in row(project, "7")) == (RESULTS, False)


@pytest.mark.parametrize("there", [True, False], ids=["a file", "no file yet"])
def test_a_file_saved_while_the_answer_is_written_is_left_as_it_was_saved(
    project: Path, capsys, monkeypatch: pytest.MonkeyPatch, there: bool
) -> None:
    path = project / ANSWERS
    saved = path.read_bytes() + b"# saved meanwhile\n"
    if not there:
        path.unlink()
    read = checklist_answer.read_checklist

    def saved_after(*asked: Any) -> Any:
        found = read(*asked)
        path.write_bytes(saved)
        return found

    monkeypatch.setattr(checklist_answer, "read_checklist", saved_after)
    capsys.readouterr()
    assert main(["checklist", "--path", str(project), "--item", "4", "--quote", RESULTS]) == 2
    assert "nothing was written" in capsys.readouterr().err
    assert path.read_bytes() == saved
