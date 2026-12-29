"""`respond --divided`, and `letter/enter` for a front end: the points of a divided letter put
into a revision round.

What is given is what `respond --letter --json` prints, as whoever read it has put it right:
they join, part and rename its pieces, and the words stay the letter's. A point's comment is its
text without the number at its start, so nobody types it; given the letter as well, its pieces
together have to be the letter, so that no line of it is lost on the way. The letter is
confidential: no error says a word of it.

A point the round has with the same words stays as it is, with its answer, so a letter may be
given twice. One it has with other words is refused, since its answer may be to those.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.answering.change import Written, changed_by
from manuscript_guard.answering.points import REVIEWER, PointRefusedError, added, only_opened
from manuscript_guard.contracts.project import Project
from manuscript_guard.letters.division import LEFT_OUT, POINT
from manuscript_guard.letters.source import Letter
from manuscript_guard.letters.told import SCHEMA
from manuscript_guard.said import say


@dataclass(frozen=True)
class PutIn:
    """What was written, how many points were added, and how many were there already."""

    written: Written
    added: int
    kept: int


def of_file(path: Path) -> dict[str, Any]:
    """The divided letter a file holds, as JSON."""
    try:
        # As bytes: `>` in the PowerShell of Windows writes UTF-16, and `json` tells which.
        return json.loads(path.read_bytes())
    except OSError as error:
        raise PointRefusedError(say("{file} could not be read: {why}", file=path.name,
                                    why=error.strerror or str(error))) from None  # fmt: skip
    except (ValueError, RecursionError):
        raise PointRefusedError(say("{file} is not JSON", file=path.name)) from None


def divided(given: Any, letter: Letter | None = None) -> list[dict[str, Any]]:
    """The reviewers of a divided letter as a round holds them, each point with its comment and
    no answer. `given` is the object `respond --letter --json` prints."""
    pieces = _pieces(given)
    if letter is not None:
        _the_letter(pieces, "".join(piece.text for piece in letter.division.pieces))
    by: dict[str, list[dict[str, str]]] = {}
    for piece in pieces:
        if piece["kind"] != POINT:
            continue
        who, name = piece["reviewer"], piece["id"].strip()
        if not REVIEWER.fullmatch(who):
            raise PointRefusedError(say(
                "a reviewer is named in small letters, figures and hyphens, such as reviewer-2 "
                "or editor, and not {reviewer}", reviewer=who or "nothing"))  # fmt: skip
        if not name:
            raise PointRefusedError(say("a point of {reviewer} has no name", reviewer=who))
        if any(point["id"] == name for point in by.get(who, ())):
            raise PointRefusedError(say(
                "{reviewer} has two points named {point}; give one of them another name",
                reviewer=who, point=name))  # fmt: skip
        by.setdefault(who, []).append(
            {"id": name, "comment": _comment(piece, who, name), "response": ""})
    if not by:
        raise PointRefusedError(say("the divided letter holds no point"))
    return [{"id": who, "points": points} for who, points in by.items()]


def put_in(
    project: Project, reviewers: list[dict[str, Any]], *, number: int | None = None,
    digest: str | None = None,
) -> PutIn:  # fmt: skip
    """The points of `reviewers` in round `number`, the last where none is given."""
    count = [0, 0]

    def new_text(text: str) -> str:
        text, *count[:] = joined(text, reviewers)
        return text

    written = changed_by(project, new_text, number=number, digest=digest)
    return PutIn(written, *count)


def joined(text: str, reviewers: list[dict[str, Any]]) -> tuple[str, int, int]:
    """`text`, a round's file, with the points of `reviewers` it does not have, how many those
    are, and how many it has."""
    document, new = yaml.safe_load(text), []
    there = {} if only_opened(document) else {
        (by["id"], point["id"]): point["comment"]
        for by in document["reviewers"] for point in by["points"]}  # fmt: skip
    for by in reviewers:
        points = [point for point in by["points"] if not _is_there(there, by["id"], point)]
        new += [{"id": by["id"], "points": points}] if points else []
    count = [sum(len(by["points"]) for by in given) for given in (new, reviewers)]
    return added(text, new) if new else text, count[0], count[1] - count[0]


def _is_there(there: Mapping[tuple[str, str], str], who: str, point: Mapping[str, str]) -> bool:
    held = there.get((who, point["id"]))
    if held is None or held.split() == point["comment"].split():
        return held is not None
    raise PointRefusedError(say(
        "nothing was written: {reviewer} has a point {point} in the round already, with other "
        "words. Give one of the two another name", reviewer=who, point=point["id"]))  # fmt: skip


def _comment(piece: Mapping[str, str], who: str, name: str) -> str:
    """The words of a point, which are the letter's, without its number."""
    said, label = piece["text"].lstrip(), piece.get("label", "").strip()
    if not said.startswith(label):
        raise PointRefusedError(say(
            "point {point} of {reviewer} does not start with its `label`", point=name,
            reviewer=who))  # fmt: skip
    said = said[len(label) :].strip()
    if not said:
        raise PointRefusedError(say("point {point} of {reviewer} has no words",
                                    point=name, reviewer=who))  # fmt: skip
    return said


def _the_letter(pieces: list[dict[str, Any]], letter: str) -> None:
    given = "".join(piece["text"] for piece in pieces)
    if given == letter:
        return
    pairs = zip(given.split("\n"), letter.split("\n"), strict=False)
    line = next((at for at, (one, other) in enumerate(pairs, 1) if one != other),
                min(given.count("\n"), letter.count("\n")) + 1)  # fmt: skip
    raise PointRefusedError(say(
        "the pieces together are not the letter: they differ from it at line {line}, so nothing "
        "was written", line=line))  # fmt: skip


def _pieces(given: Any) -> list[dict[str, Any]]:
    is_one = isinstance(given, dict) and given.get("schema") == SCHEMA
    pieces = given.get("pieces") if is_one else None
    if not isinstance(pieces, list) or not all(map(_is_a_piece, pieces)):
        raise PointRefusedError(say(
            "this is not a divided letter, which is what `manuscript-guard respond --letter FILE "
            "--json` prints"))  # fmt: skip
    return pieces


def _is_a_piece(piece: Any) -> bool:
    if not isinstance(piece, dict) or piece.get("kind") not in (POINT, LEFT_OUT):
        return False
    needs = ("text", "reviewer", "id") if piece["kind"] == POINT else ("text",)
    return all(isinstance(piece.get(key), str) for key in needs) and isinstance(
        piece.get("label", ""), str)  # fmt: skip


__all__ = ["PutIn", "divided", "joined", "of_file", "put_in"]
