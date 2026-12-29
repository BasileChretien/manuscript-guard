"""Where on its line the words of a finding stand: the first column and the last, as
`check --json` gives them and `lsp` underlines them.

A gate gives the place it knows: `span`, where the words start and end in the file's text, or
`at`, where they start, by which it numbers its keys. This turns either into columns, in one
place, so that the two reports of one finding never point at two.

Nothing is guessed:

- a `span` is taken where it starts on the line the finding names. One with no length stands
  for the binding written there, to its closing brace, where the gate knows only its start.
  So does `at`, and for a binding alone: it may count in a text that is not the file's, a
  figure's for instance;
- a finding with neither, whose `context` quotes the words it is about, is placed where that
  quote stands on its line, if it stands there once;
- any other finding keeps the column its gate gave it, or none, and says its line alone.

Words that go on to the next line are placed to the end of their first one. A byte-order mark
at the start of a file is no character of its first line here, though the gates read it as one:
whoever shows the text, an editor for one, shows none.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

from manuscript_guard.findings import Finding

#: A binding as it is written, in Markdown and in LaTeX.
_BINDING = re.compile(r"\{\{[^{}]*\}\}|\\mg\s*\{[^{}]*\}")
#: A larger file is a data file and no text: it is not read again for a column.
LARGEST = 20_000_000
#: The byte-order mark, as the gates' reading of a file that has one begins (`read_text`).
_MARK = "\ufeff"


class Lines:
    """A text, and where each of its lines starts and ends. A line ends at a line feed and
    nowhere else, as the readers count them."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.starts = [0, *(found.end() for found in re.finditer("\n", text))]

    def at(self, line: int) -> tuple[int, int] | None:
        """Where line `line` (from 1) starts and ends, or None where there is none."""
        if not 1 <= line <= len(self.starts):
            return None
        last = line == len(self.starts)
        return self.starts[line - 1], len(self.text) if last else self.starts[line] - 1

    def of(self, offset: int) -> int:
        return bisect_right(self.starts, offset)


class Place(NamedTuple):
    """Words no finding is about, a number `bind` lists for one, counted as a finding's are."""

    line: int
    span: tuple[int, int]
    at: int | None = None
    col: int | None = None
    context: str = ""


def columns(finding: Finding | Place, lines: Lines | None) -> tuple[int | None, int | None]:
    """The first column of the finding's words on its line and the last, both from 1 and in
    characters; None for either that is not known."""
    first, last = _counted(finding, lines)
    if lines is None or finding.line != 1 or not lines.text.startswith(_MARK):
        return first, last
    # Words that begin at the mark begin at the first character.
    return tuple(None if at is None else max(at - 1, 1) for at in (first, last))


def _counted(finding: Finding | Place, lines: Lines | None) -> tuple[int | None, int | None]:
    """The same, in the text as the gates read it, a mark at its start being a character."""
    line = lines.at(finding.line) if lines is not None and finding.line is not None else None
    words = _words(finding, lines.text, line) if line is not None else None
    if words is None:
        return finding.col, None
    first, end = words
    # A reading of LaTeX may stand `%` at the backslash of `\\%`: the sign goes with it.
    if lines.text[end - 1 : end] == "\\" and lines.text[end : end + 1] in {*"%&#_$"}:
        end += 1
    shown = lines.text[first : min(end, line[1])].rstrip()
    return first - line[0] + 1, first - line[0] + max(len(shown), 1)


def _words(
    finding: Finding | Place, text: str, line: tuple[int, int]
) -> tuple[int, int] | None:
    """Where the finding's words start in `text` and where they end, or None where that is
    not known."""
    start, end = line
    first, last = finding.span or (finding.at, finding.at)
    if first is not None:
        if not start <= first < end:
            return None
        if first < last:
            return first, last
        bound = _BINDING.match(text, first)
        return bound.span() if bound is not None else None
    if finding.context and finding.col is None:
        first = text.find(finding.context, start, end)
        if first >= 0 and text.find(finding.context, first + 1, end) < 0:
            return first, first + len(finding.context)
    return None


def as_json(findings: Iterable[Finding], read: Callable[[Path], str | None]) -> list[dict]:
    """Each finding as `--json` gives it, with its place and what answers it (its `route`).
    `read` gives the text of the file a finding names, or None where there is none to read."""
    # Read here, since the routes are written over the findings' own module.
    from manuscript_guard.guide.routes import said_route

    held: dict[Path, Lines | None] = {}

    def lines_of(finding: Finding) -> Lines | None:
        path = finding.path
        if path is None or finding.line is None:
            return None
        if path not in held:
            text = read(path)
            held[path] = None if text is None else Lines(text)
        return held[path]

    def placed(finding: Finding) -> dict:
        first, last = columns(finding, lines_of(finding))
        return {"col": first, "last_col": last}

    out = []
    for finding in findings:
        said = {**finding.as_dict(), **placed(finding), "route": said_route(finding)}
        gathered = getattr(finding, "forms", ())
        if gathered:
            said["forms"] = [{**form, **placed(warning)}
                             for form, (_word, warning) in zip(said["forms"], gathered,
                                                               strict=True)]  # fmt: skip
        out.append(said)
    return out


def on_disk(path: Path) -> str | None:
    """The text of a file as the gates read it, or None where it is none, or no longer there."""
    from manuscript_guard.contracts._schema import ContractError, read_text

    try:
        if path.stat().st_size > LARGEST:
            return None
        return read_text(path)
    except (ContractError, OSError):
        return None
