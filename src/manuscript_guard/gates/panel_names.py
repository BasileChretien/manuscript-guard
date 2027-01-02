"""The name of a round's panel: `panel-<n>.yaml`, with n from 1 and no zero before it.

One file is then the panel of a round, and its number leads to it: what counts the rounds finds
the files by their names, and a run, a record and `review --panel` go from the number to the file.
Where the two took different names for one, `panel-01.yaml` was round 1 to the check, twice where
`panel-1.yaml` was there too, and a run asked the engine's own reviewers in place of the authors'.
So any other name is no round, and is said with the name to give the file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.said import say

#: The number of a round as the name of its panel has it.
_ROUND_NUMBER = re.compile(r"[1-9][0-9]*")


def _numbered(root: Path) -> list[tuple[str, Path]]:
    """What stands for the number in the name of each file of `root` named as a panel is."""
    return [(path.stem.split("-", 1)[1], path) for path in root.glob("panel-*.yaml")]


def panels_in(root: Path) -> list[tuple[int, Path]]:
    """The rounds of `root`, where a manuscript's panels are or a plan's."""
    return sorted((int(number), path) for number, path in _numbered(root)
                  if _ROUND_NUMBER.fullmatch(number))  # fmt: skip


@dataclass(frozen=True)
class Misnamed:
    """A file named nearly as a panel is, which is read as none."""

    path: Path
    #: The round its name gives in another way, 1 for `panel-01.yaml`, or None where it gives none.
    number: int | None
    message: str
    hint: str


def misnamed_in(root: Path) -> list[Misnamed]:
    """The files of `root` that a round's panel may be in and is not read from, each with the
    name to give it."""
    right = {number for number, _path in panels_in(root)}
    following = f"panel-{max(right, default=0) + 1}.yaml"
    return [_misnamed(path, number, right, following)
            for number, path in sorted(_numbered(root))
            if not _ROUND_NUMBER.fullmatch(number)]  # fmt: skip


def _misnamed(path: Path, typed: str, right: set[int], following: str) -> Misnamed:
    try:
        number = int(typed)
    except ValueError:
        return Misnamed(path, None, say(
            "{file} is not read: its name gives no round, as panel-1.yaml does", file=path.name,
        ), say(
            "if it is the panel of a round, name it {panel}; if it is a copy or a note, keep it "
            "in another folder", panel=following,
        ))  # fmt: skip
    if number < 1:
        return Misnamed(path, number, say(
            "{file} is not read: rounds are numbered from 1", file=path.name,
        ), say(
            "give it the number of its round, as in {panel}, and give the folder of its readings "
            "the same number", panel=following,
        ))  # fmt: skip
    panel = f"panel-{number}.yaml"
    if number in right:
        return Misnamed(path, number, say(
            "{file} is not read: round {number} has its panel in {panel}",
            file=path.name, number=number, panel=panel,
        ), say(
            "put in {panel} what this file adds to it, and keep this one in another folder; if "
            "it is a round of its own, name it {following}", panel=panel, following=following,
        ))  # fmt: skip
    return Misnamed(path, number, say(
        "{file} is not read: the panel of round {number} is named {panel}",
        file=path.name, number=number, panel=panel,
    ), say(
        "name it {panel}: until then the round is not counted, nor what was found in it",
        panel=panel,
    ))  # fmt: skip


def panel_elsewhere(root: Path, *numbers: int) -> Misnamed | None:
    """The file that may hold the panel of one of these rounds where none has its name, so that
    nobody else is asked in the place of those it lists: one that gives its number in another
    way, or, where no round has a panel, one numbered before the first or with no number."""
    right = {number for number, _path in panels_in(root)}
    for one in misnamed_in(root):
        number = one.number
        if number is None or number < 1:
            found = not right
        else:
            found = number in numbers and number not in right
        if found:
            return one
    return None
