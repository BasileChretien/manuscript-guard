"""An open document edited since the check read it: which findings it shows, and where.

Its diagnostics are the check's for that file, without those G2's pass over one file gave on
the text the check read, together with that pass's findings on the unsaved text. The two are
matched one for one by gate, code, line, column and message, so a finding of another check,
of G2 or another gate, stands whatever its code. The check's findings move by the lines added
or removed above them; one on a line that was edited stays on that line until the next save.
With the reading while typing off, the check's findings all stand, moved the same way.
"""

from __future__ import annotations

import difflib
from collections import Counter
from collections.abc import Callable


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


def said(finding: dict) -> tuple:
    """What tells one finding from another at its place."""
    return (finding.get("gate"), finding.get("code"), finding.get("line"), finding.get("col"),
            finding.get("message"))  # fmt: skip


def merged(
    checked: list[dict],
    before: list[str],
    now: list[str],
    typed: list[dict] | None,
    passed: list[dict] | None = None,
) -> list[dict]:
    """The findings an edited document shows: the check's (`checked`, read from `before`),
    moved to `now`, without those the pass gave on `before` (`passed`), and the pass's over
    `now` (`typed`). `typed` None: the reading while typing is off, and the check's all stand."""
    where = moved(before, now)
    left = Counter(said(finding) for finding in passed or ()) if typed is not None else Counter()
    out = []
    for finding in checked:
        if left[said(finding)] > 0:
            left[said(finding)] -= 1
            continue
        line = finding.get("line")
        out.append({**finding, "line": where(line)} if isinstance(line, int) else finding)
    return out + (typed or [])
