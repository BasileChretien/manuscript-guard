"""`letter/enter`: the points of a divided letter put in the open round, for a front end, by the
process one starts. The letter here is invented."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml

pytest.importorskip("pygls")

from test_serve import Serve  # noqa: E402

from manuscript_guard.cli import main  # noqa: E402

LETTER = "Dear author,\n\nReferee #2\n3. State the dose\nand the unit.\n4. Name the drug.\n"
WRONG, CHANGED = -32602, -32003


@pytest.fixture(scope="module")
def served() -> Iterator[Serve]:
    server = Serve()
    yield server
    server.end()


@pytest.fixture
def opened(project: Path) -> Path:
    assert main(["respond", str(project), "--open"]) == 0
    return project


def _file(project: Path) -> Path:
    return project / "revision" / "round-1.yaml"


def _digest(project: Path) -> str:
    return hashlib.sha256(_file(project).read_bytes()).hexdigest()


def _divided(served: Serve, text: str = LETTER) -> dict:
    return served.ask("letter/divide", text=text)["result"]


def _asked(served: Serve, project: Path, **more: object) -> dict:
    given = {"folder": str(project), "digest": _digest(project), "text": LETTER,
             "divided": _divided(served), **more}  # fmt: skip
    return served.ask("letter/enter", **given)


def test_the_points_go_in_and_the_digest_is_the_file_s(served: Serve, opened: Path) -> None:
    said = _asked(served, opened, text=LETTER.replace("\n", "\r\n"))["result"]
    assert said == {"file": "revision/round-1.yaml", "digest": _digest(opened),
                    "added": 2, "kept": 0}  # fmt: skip
    (reviewer,) = yaml.safe_load(_file(opened).read_text(encoding="utf-8"))["reviewers"]
    assert [(point["id"], point["comment"]) for point in reviewer["points"]] == [
        ("2.3", "State the dose\nand the unit."), ("2.4", "Name the drug.")]  # fmt: skip
    again = _asked(served, opened, round=1)["result"]
    assert again == {**said, "added": 0, "kept": 2}


def test_a_letter_longer_than_a_command_line_goes_in(served: Serve, opened: Path) -> None:
    text = LETTER + "".join(f"{n}. {'State the dose. ' * 60}\n" for n in range(5, 60))
    assert len(text) > 32_767
    said = _asked(served, opened, text=text, divided=_divided(served, text))
    assert said["result"]["added"] == 57


@pytest.mark.parametrize("typed", [
    "comment: Please state: {}", "comment: [{}]", "comment: '{}", "comment: {{{}: 1}}",
    "{}: words\n        comment: a",
])  # fmt: skip
def test_a_round_that_cannot_be_read_says_no_word_of_it(opened: Path, typed: str) -> None:
    """PyYAML and the schema both quote what stands there, and the server writes an error to
    its log (review of #1342)."""
    words, server = "the dose nobody else may read", Serve()
    head = _file(opened).read_text(encoding="utf-8").partition("reviewers:")[0]
    _file(opened).write_text(
        f"{head}reviewers:\n  - id: reviewer-2\n    points:\n      - id: '2.3'\n"
        f"        {typed.format(words)}\n        response: ''\n", encoding="utf-8")  # fmt: skip
    said = _asked(server, opened)["error"]
    server.end()
    assert said["code"] == WRONG and "round-1.yaml does not have the form of a round" in said[
        "message"]  # fmt: skip
    assert words not in json.dumps(said) and words.encode() not in b"".join(server.said)


def test_a_round_saved_since_it_was_read_is_refused(served: Serve, opened: Path) -> None:
    before = _file(opened).read_bytes()
    said = _asked(served, opened, digest="0" * 64)["error"]
    assert said["code"] == CHANGED and "has changed since it was read" in said["message"]
    assert _file(opened).read_bytes() == before


def _lost(asked: dict) -> None:
    asked["divided"]["pieces"].pop(0)


@pytest.mark.parametrize(("change", "says"), [
    (_lost, "not the letter"),
    (lambda asked: asked.update(divided=[1]), "not a divided letter"),
    (lambda asked: asked.update(divided=None), "not a divided letter"),
    (lambda asked: asked["divided"].update(schema="half \ud83d"), "half of a character"),
    (lambda asked: asked.update(text=3), "takes `text`"),
    (lambda asked: asked.update(digest=None), "takes `digest`"),
    (lambda asked: asked.update(round="1"), "takes `round`"),
    (lambda asked: asked.update(round=True), "takes `round`"),
    (lambda asked: asked.update(round=7), "no round 7"),
    (lambda asked: asked.update(folder=3), "not a folder"),
])  # fmt: skip
def test_what_cannot_go_in_is_said_and_changes_nothing(
    served: Serve, opened: Path, change: Callable[[dict], object], says: str
) -> None:
    before = _file(opened).read_bytes()
    asked = {"folder": str(opened), "digest": _digest(opened), "text": LETTER,
             "divided": _divided(served)}  # fmt: skip
    change(asked)
    said = served.ask("letter/enter", **asked)["error"]
    assert said["code"] == WRONG and says in said["message"]
    assert _file(opened).read_bytes() == before


def test_a_folder_with_no_round_says_how_to_open_one(served: Serve, project: Path) -> None:
    said = served.ask("letter/enter", folder=str(project), digest="0" * 64, text=LETTER,
                      divided=_divided(served))["error"]  # fmt: skip
    assert said["code"] == WRONG and "respond --open" in said["message"]


def test_the_letter_is_in_no_error_and_no_log(opened: Path) -> None:
    server, typed = Serve(), "Words written to one author alone."
    text = f"Referee #2\n3. {typed}\n"
    divided = _divided(server, text)
    point = divided["pieces"][-1]
    asked = {"folder": str(opened), "digest": _digest(opened), "text": text}
    for change in ({"label": typed + "?"}, {"text": typed}, {"id": ""}, {"kind": typed}):
        pieces = [*divided["pieces"][:-1], {**point, **change}]
        said = server.ask("letter/enter", **asked, divided={**divided, "pieces": pieces})
        assert typed not in json.dumps(said["error"])
    server.send({"id": 1, "method": "letter/enter", "params": {**asked, "divided": divided}})
    assert "result" in server.ask("letter/enter", **asked, divided=divided)
    server.end()
    assert typed.encode() not in b"".join(server.said)
