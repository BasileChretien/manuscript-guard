"""A divided letter as data: what `respond --letter --json` prints, and what `letter/divide`
answers in a server. Its schema is `contracts/schemas/letter.schema.json`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from manuscript_guard.hidden.screen import said
from manuscript_guard.hidden.word import Reading
from manuscript_guard.hidden.words import printable
from manuscript_guard.letters.division import POINT, WHY, Division, Doubt, Piece
from manuscript_guard.letters.source import Letter

SCHEMA = "manuscript-guard/letter/1"


def document(letter: Letter, file: Path | None = None) -> dict[str, Any]:
    """The letter as one object. Its pieces come in the letter's order, and their texts one
    after the other are the letter."""
    division = letter.division
    return {
        "schema": SCHEMA,
        "source": {"file": None if file is None else str(file), "format": letter.form},
        "screened": screened(letter.screened),
        "counts": counts(division),
        "doubts": _doubts(division.doubts),
        "reviewers": [vars(one) for one in division.reviewers],
        "pieces": [_piece(piece) for piece in division.pieces],
    }


def counts(division: Division) -> dict[str, int]:
    points = [piece for piece in division.pieces if piece.kind == POINT]
    text = "".join(piece.text for piece in division.pieces)
    return {
        "lines": text.count("\n") + (bool(text) and not text.endswith("\n")),
        "points": len(points),
        "left_out": len(division.pieces) - len(points),
        "unsure": sum(bool(piece.doubts) for piece in points),
    }


def screened(reading: Reading) -> dict[str, Any]:
    """What a letter, or a co-author's file, hides from its reader, as `screen --json` says it."""
    return {
        "found": [vars(item) for item in reading.found],
        "unread": list(reading.unread),
        "more": reading.more,
        "notes": list(reading.notes),
        "said": [printable(line) for line in said(reading)],
    }


def _doubts(doubts: tuple[Doubt, ...]) -> list[dict[str, str]]:
    return [{"code": doubt.code, "says": doubt.says} for doubt in doubts]


def _piece(piece: Piece) -> dict[str, Any]:
    shared = {"kind": piece.kind, "text": piece.text, "first": piece.first, "last": piece.last,
              "doubts": _doubts(piece.doubts)}  # fmt: skip
    if piece.kind != POINT:
        return {**shared, "why": piece.why, "says": WHY[piece.why]}
    return {**shared, "reviewer": piece.reviewer, "id": piece.id, "named": piece.named,
            "section": piece.section, "number": piece.number, "label": piece.label,
            "comment": piece.comment}  # fmt: skip
