"""`respond --divided`: the points of a divided letter put into a revision round.

That every line of the round's file stays, over any letter and any layout, is
`tests/test_properties.py::test_a_letter_s_points_go_into_a_round_and_every_line_there_stays`.
The letter here is invented.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import main

LETTER = """\
Dear Dr Example,

Reviewer 1

1. Please state the dose
in the Methods.

2) Who read the records: "A" or B?

Reviewer 2:
1. Report the interval.

Yours sincerely,
The editor
"""
POINTS = {
    "reviewer-1": {"1.1": "Please state the dose\nin the Methods.",
                   "1.2": 'Who read the records: "A" or B?'},
    "reviewer-2": {"2.1": "Report the interval."},
}  # fmt: skip


@pytest.fixture
def letter(tmp_path: Path) -> Path:
    path = tmp_path / "decision.txt"
    path.write_text(LETTER, encoding="utf-8", newline="\n")
    return path


@pytest.fixture
def division(letter: Path, capsys: pytest.CaptureFixture[str]) -> dict:
    """What `respond --letter --json` prints of the letter."""
    assert main(["respond", "--letter", str(letter), "--json"]) == 0
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def opened(project: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    assert main(["respond", str(project), "--open"]) == 0
    capsys.readouterr()
    return project


def _note(project: Path) -> Path:
    return project / "revision" / "round-1.yaml"


def _held(project: Path) -> dict[str, dict[str, str]]:
    document = yaml.safe_load(_note(project).read_text(encoding="utf-8"))
    return {by["id"]: {point["id"]: point["comment"] for point in by["points"]}
            for by in document["reviewers"]}  # fmt: skip


def _put(project: Path, division: dict, *more: str) -> int:
    file = project.parent / "divided.json"
    file.write_text(json.dumps(division), encoding="utf-8")
    return main(["respond", str(project), "--divided", str(file), *more])


def test_a_letter_s_points_take_the_place_of_the_one_a_round_opens_with(
    opened: Path, letter: Path, division: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _put(opened, division, "--letter", str(letter)) == 0
    assert "3 points added to revision/round-1.yaml" in capsys.readouterr().out
    assert _held(opened) == POINTS


def test_a_comment_in_the_point_a_round_opens_with_is_not_dropped_with_it(
    opened: Path, division: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _note(opened).read_text(encoding="utf-8")
    at = text.index("comment: Quote the reviewer")
    margin = " " * (at - text.rindex("\n", 0, at) - 1)
    typed = text[:at] + "# The first author has the letter.\n" + margin + text[at:]
    _note(opened).write_text(typed, encoding="utf-8")
    assert _put(opened, division) == 2
    assert "a comment on line" in capsys.readouterr().err
    assert _note(opened).read_text(encoding="utf-8") == typed


@pytest.mark.parametrize("written_in", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le"])
def test_the_divided_letter_is_read_as_a_terminal_wrote_it(
    opened: Path, division: dict, written_in: str, tmp_path: Path
) -> None:
    """`> divided.json` in the PowerShell that Windows has writes UTF-16 (review of #1342)."""
    given = tmp_path / "divided.json"
    given.write_text(json.dumps(division, ensure_ascii=False), encoding=written_in)
    assert main(["respond", str(opened), "--divided", str(given)]) == 0
    assert _held(opened) == POINTS


def test_a_round_that_is_none_is_said_by_its_place(
    opened: Path, division: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _note(opened).read_text(encoding="utf-8")
    for old, new, said in (
        ("comment:", "comment: a: b #", "cannot be read as YAML"),
        ("comment:", "comment: [a] #", "reviewers/0/points/0/comment is not what a round holds"),
        ("comment:", "remark:", "'comment' is a required property"),
        ("received_on:", "received_on: 2026-02-31 #", "it cannot be read as YAML"),
    ):
        assert text.count(old) == 1, old
        _note(opened).write_text(text.replace(old, new), encoding="utf-8")
        assert _put(opened, division) == 2
        assert said in capsys.readouterr().err


def test_what_a_divided_letter_does_not_tell(
    opened: Path, division: dict, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A piece somebody split before "2.5 mg" and left its label with, and a point renamed in
    the round after it went in."""
    piece = {"kind": "point", "reviewer": "reviewer-1", "id": "1.9", "label": "2. ",
             "text": "2.5 mg was given."}  # fmt: skip
    assert _put(opened, {**division, "pieces": [piece]}) == 0
    assert _held(opened) == {"reviewer-1": {"1.9": "5 mg was given."}}
    text = _note(opened).read_text(encoding="utf-8")
    assert text.count("1.9") == 1
    _note(opened).write_text(text.replace("1.9", "1.8"), encoding="utf-8")
    assert _put(opened, {**division, "pieces": [piece]}) == 0
    assert _held(opened) == {"reviewer-1": dict.fromkeys(("1.8", "1.9"), "5 mg was given.")}


def test_a_point_that_is_there_keeps_its_answer(
    opened: Path, division: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    """A letter may be given again, once a piece of it was found to be a point as well."""
    assert _put(opened, division) == 0
    assert main(["respond", str(opened), "--point", "1.2", "--response", "Two of us did."]) == 0
    aside = next(piece for piece in division["pieces"] if piece["text"].startswith("Dear"))
    aside |= {"kind": "point", "reviewer": "editor", "id": "E1"}
    capsys.readouterr()
    assert _put(opened, division) == 0
    assert "1 point added" in (said := capsys.readouterr().out) and "3 there already" in said
    assert _held(opened) == {**POINTS, "editor": {"E1": "Dear Dr Example,"}}
    assert "response: Two of us did." in _note(opened).read_text(encoding="utf-8")
    before = _note(opened).read_bytes()
    assert _put(opened, division) == 0 and _note(opened).read_bytes() == before


def test_two_pieces_joined_and_a_reviewer_renamed_are_put_in_so(
    opened: Path, letter: Path, division: dict
) -> None:
    """As a page sends them back: the words of both, and the number of the first gone."""
    first, second, third = (one for one in division["pieces"] if one["kind"] == "point")
    first["text"] += second["text"]
    division["pieces"].remove(second)
    third |= {"reviewer": "statistician", "id": "S1"}
    assert _put(opened, division, "--letter", str(letter)) == 0
    assert _held(opened) == {
        "reviewer-1": {"1.1": "Please state the dose\nin the Methods.\n\n2) Who read the records: "
                              '"A" or B?'},
        "statistician": {"S1": "Report the interval."}}  # fmt: skip


def _point(division: dict, name: str) -> dict:
    return next(one for one in division["pieces"] if one.get("id") == name)


def _lost(division: dict) -> None:
    division["pieces"].pop(0)


def _reworded(division: dict) -> None:
    _point(division, "1.1")["text"] = "1. Please state the dose\nin the Results.\n\n"


@pytest.mark.parametrize(("change", "says"), [(_lost, "line 1"), (_reworded, "line 6")])
def test_a_piece_lost_or_reworded_is_told_from_the_letter(
    opened: Path, letter: Path, division: dict, capsys: pytest.CaptureFixture[str],
    change: Callable[[dict], None], says: str,
) -> None:  # fmt: skip
    before = _note(opened).read_bytes()
    change(division)
    assert _put(opened, division, "--letter", str(letter)) == 2
    assert says in capsys.readouterr().err and _note(opened).read_bytes() == before


@pytest.mark.parametrize(("change", "says"), [
    (lambda d: _point(d, "1.2").update(id="1.1"), "two points named 1.1"),
    (lambda d: _point(d, "1.2").update(id=" "), "has no name"),
    (lambda d: _point(d, "1.2").update(reviewer="Reviewer 1"), "Reviewer 1"),
    (lambda d: _point(d, "1.2").update(text="2) \n"), "has no words"),
    (lambda d: _point(d, "1.2").update(label="7. "), "does not start with its `label`"),
    (lambda d: _point(d, "1.2").pop("reviewer"), "not a divided letter"),
    (lambda d: d.update(pieces=[one for one in d["pieces"] if one["kind"] != "point"]),
     "holds no point"),
    (lambda d: d.update(schema="another"), "not a divided letter"),
])  # fmt: skip
def test_what_is_no_division_of_a_letter_changes_nothing(
    opened: Path, division: dict, capsys: pytest.CaptureFixture[str],
    change: Callable[[dict], object], says: str,
) -> None:  # fmt: skip
    before = _note(opened).read_bytes()
    change(division)
    assert _put(opened, division) == 2
    assert says in capsys.readouterr().err and _note(opened).read_bytes() == before


@pytest.mark.parametrize(("given", "says"), [
    (["--divided", "gone.json"], "could not be read"),
    (["--divided", __file__], "not JSON"),
    (["--divided", "d.json", "--point", "1.1"], "no other change"),
    (["--divided", "d.json", "--comment", "x"], "no other change"),
    (["--divided", "d.json", "--open"], "a round that is open"),
    (["--divided", "d.json", "--word"], "a round that is open"),
])  # fmt: skip
def test_what_does_not_go_with_a_divided_letter_is_said(
    opened: Path, capsys: pytest.CaptureFixture[str], given: list[str], says: str
) -> None:
    before = _note(opened).read_bytes()
    assert main(["respond", str(opened), *given]) == 2
    assert says in capsys.readouterr().err and _note(opened).read_bytes() == before


def test_a_round_saved_since_it_was_read_is_not_written(
    opened: Path, division: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _note(opened).read_bytes()
    assert _put(opened, division, "--digest", "0" * 64) == 2
    assert "has changed since it was read" in capsys.readouterr().err
    assert _note(opened).read_bytes() == before
    assert _put(opened, division, "--digest", hashlib.sha256(before).hexdigest()) == 0


def test_a_program_is_given_the_round_as_it_then_stands(
    opened: Path, division: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _put(opened, division, "--json") == 0
    (one,) = json.loads(capsys.readouterr().out)["rounds"]
    assert {by["id"]: [point["id"] for point in by["points"]] for by in one["reviewers"]} == {
        who: list(points) for who, points in POINTS.items()}  # fmt: skip
