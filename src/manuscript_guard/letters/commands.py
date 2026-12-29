"""`respond --letter`: a journal's letter, divided into its reviewers' points, said and not
written. It needs no project, and changes nothing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from manuscript_guard.findings import cut
from manuscript_guard.hidden.words import printable
from manuscript_guard.letters import told
from manuscript_guard.letters.division import POINT, WHY, Piece
from manuscript_guard.letters.source import Letter, LetterUnreadable, of_file

#: What `respond` does with a round, none of which goes with reading a letter.
_OTHERS = {"open": "--open", "source": "--from", "sent": "--sent", "submission": "--submission",
           "force": "--force", "word": "--word", "point": "--point"}  # fmt: skip
#: How much of a piece's first line is shown.
_SHOWN = 72
#: How many of the things a screening found are said.
_HIDDEN = 20


def cmd_letter(args: argparse.Namespace) -> int:
    given = [flag for name, flag in _OTHERS.items() if getattr(args, name) not in (None, False)]
    if given:
        print(f"manuscript-guard: --letter reads a letter and opens no round, so it is given "
              f"without {' or '.join(given)}", file=sys.stderr)  # fmt: skip
        return 2
    path: Path = args.letter
    if not path.is_file():
        print(printable(f"manuscript-guard: {path} does not exist"), file=sys.stderr)
        return 2
    try:
        letter = of_file(path)
    except LetterUnreadable as error:
        print(printable(f"manuscript-guard: {error}"), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(told.document(letter, path), indent=2, ensure_ascii=True))
    else:
        print("\n".join(_lines(letter, path)))
    return 0


def _lines(letter: Letter, path: Path) -> list[str]:
    from manuscript_guard.hidden.screen import said

    division, counts = letter.division, told.counts(letter.division)
    aside = counts["left_out"]
    out = [printable(f"{path}: {_many(counts['points'], 'point')} from "
                     f"{_many(len(division.reviewers), 'reviewer')}, {counts['unsure']} not sure; "
                     f"{_many(aside, 'part')} of the letter {'is' if aside == 1 else 'are'} no "
                     "point")]  # fmt: skip
    if hidden := said(letter.screened):
        out += ["  hidden from its reader, or words to a model, to be read as data:",
                *(f"    {printable(line)}" for line in hidden[:_HIDDEN])]  # fmt: skip
        if len(hidden) > _HIDDEN:
            out.append(f"    and {len(hidden) - _HIDDEN} more; `manuscript-guard screen --json` "
                       "says them")  # fmt: skip
    out += [f"  not sure: {doubt.says}" for doubt in division.doubts]
    for who in division.reviewers:
        named = f"{who.named} ({who.id})" if who.named else who.id
        out += ["", printable(named)]
        for piece in division.pieces:
            if piece.kind == POINT and piece.reviewer == who.id:
                out += _said(piece, piece.id, piece.comment)
    if aside:
        out += ["", "No point:"]
        for piece in division.pieces:
            if piece.kind != POINT:
                out += _said(piece, WHY[piece.why], piece.text)
    return [*out, "", "Nothing was written. `--json` gives each piece whole."]


def _many(count: int, one: str) -> str:
    return f"{count} {one}{'' if count == 1 else 's'}"


def _said(piece: Piece, name: str, text: str) -> list[str]:
    first = next((line.strip() for line in text.split("\n") if line.strip()), "")
    more = len(first) > _SHOWN or len(text.strip().split("\n")) > 1
    where = f"line {piece.first}" if piece.first == piece.last else (
        f"lines {piece.first}-{piece.last}")  # fmt: skip
    return [printable(f"  {name}  ({where})  {cut(first, _SHOWN)}{' ...' if more else ''}"),
            *(f"      not sure: {doubt.says}" for doubt in piece.doubts)]  # fmt: skip
