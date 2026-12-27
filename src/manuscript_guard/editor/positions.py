"""Where a finding stands in the editor: its line and its columns as LSP counts them.

`check --json` counts lines and columns from 1, and a column in characters. LSP counts from 0,
and a column in UTF-16 code units, where a character outside the Basic Multilingual Plane
counts as two, unless the client offered another encoding first (position encodings, LSP
3.17), which pygls chooses. The underline runs from a finding's first column to its last; where
the last is not known, to the end of the word at the first.
"""

from __future__ import annotations

from dataclasses import dataclass

#: The position encodings this server speaks, as LSP names them.
UTF8 = "utf-8"
UTF16 = "utf-16"
UTF32 = "utf-32"

#: What is left off the end of the word a finding's underline covers.
TRAILING = ",;:.)]"

#: A byte-order mark: `check` reads it as the first character of a file's first line, and an
#: editor leaves it out of the document.
BOM = "﻿"


@dataclass(frozen=True)
class Span:
    """A finding's place on one line, in the editor's code units, counted from 0."""

    line: int
    start: int
    end: int


def lines_of(text: str) -> list[str]:
    """The text's lines as an editor counts them, without their ends: a line ends at `\\n`,
    and a `\\r` before it is part of the end."""
    return [line.removesuffix("\r") for line in text.split("\n")]


def units(text: str, encoding: str) -> int:
    """How many code units `text` is in the position encoding."""
    if encoding == UTF32:
        return len(text)
    if encoding == UTF8:
        return len(text.encode("utf-8"))
    return len(text.encode("utf-16-le")) // 2


def word_end(line: str, start: int) -> int:
    """Where the word at `start` ends, in characters: at white space, with a trailing comma,
    semicolon, colon, full stop or closing bracket left out, though never all of it."""
    end = start
    while end < len(line) and not line[end].isspace():
        end += 1
    while end - 1 > start and line[end - 1] in TRAILING:
        end -= 1
    return end


def span(
    lines: list[str], line: int | None, col: int | None, encoding: str, last: int | None = None
) -> Span:
    """Where a finding at `line`, from `col` to `last` (each from 1, in characters, as `check`
    counts them), stands in a document of `lines`. No line is the first; a line past the end is
    the last. No column covers the line's text."""
    at = 0 if line is None else min(max(line - 1, 0), max(len(lines) - 1, 0))
    text = lines[at] if lines else ""
    if col is None:
        start = len(text) - len(text.lstrip())
        end = len(text.rstrip())
    else:
        start = min(max(col - 1, 0), len(text))
        end = word_end(text, start) if last is None else max(min(last, len(text)), start)
    return Span(at, units(text[:start], encoding), units(text[:end], encoding))
