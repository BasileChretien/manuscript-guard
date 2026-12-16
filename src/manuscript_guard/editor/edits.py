"""An open document edited since the check read it: which findings it shows, and where.

Its diagnostics are the check's for that file, without those G2's pass over one file makes
(matched by gate and code together, since another gate may use the same code), together with
that pass's findings on the unsaved text. The check's findings move by the lines added or
removed above them; one on a line that was edited stays on that line until the next save.
With the reading while typing off, the check's findings all stand, moved the same way.
"""

from __future__ import annotations

import difflib
from collections.abc import Callable

from manuscript_guard.gates.numbers_file import CODES
from manuscript_guard.gates.numbers_said import GATE


def moved(before: list[str], now: list[str]) -> Callable[[int], int]:
    """Where each line of `before` (from 1) is in `now`: a line kept is where it went, and a
    line edited or taken out stays at its place in what replaced it."""
    table: dict[int, int] = {}
    matcher = difflib.SequenceMatcher(a=before, b=now, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        for i in range(i1, i2):
            if tag == "equal":
                table[i] = j1 + (i - i1)
            else:
                table[i] = min(j1 + (i - i1), max(j2 - 1, j1))
    last = max(len(now) - 1, 0)

    def where(line: int) -> int:
        return min(table.get(line - 1, line - 1), last) + 1

    return where


def is_the_pass(finding: dict) -> bool:
    """Whether G2's pass over one file gives this finding."""
    return finding.get("gate") == GATE and finding.get("code") in CODES


def merged(
    checked: list[dict],
    before: list[str],
    now: list[str],
    typed: list[dict] | None,
) -> list[dict]:
    """The findings an edited document shows: the check's (`checked`, read from `before`),
    moved to `now`, with the pass's over `now` (`typed`) in place of those the pass gives.
    `typed` None: the reading while typing is off, and the check's all stand."""
    where = moved(before, now)
    out = [
        {**finding, "line": where(finding["line"])} if isinstance(finding.get("line"), int)
        else finding
        for finding in checked
        if typed is None or not is_the_pass(finding)
    ]  # fmt: skip
    return out + (typed or [])
