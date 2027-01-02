"""A plain command of the authors' own, read as what it prints, where `compare` or a model on this
computer is given a LaTeX paper's text.

`\\newcommand{\\total}{412}` and "We counted \\total{} adults" print "We counted 412 adults". The
reader (`text/latex/mask.py`) leaves the command's name out and reads its arguments. Here one is
read as what it prints where that is exact:

- it is defined once, or each time alike, in the paper's own files, and prints only what
  `text.latex.defined.Commands.pieces` knows;
- each of its arguments stands in braces, and prints once and in order, so that the words of an
  argument are read as they are typed there;
- no hyphen or quotation mark of it touches another, since TeX makes one sign of the two.

Any other keeps its name. So does one in a formula, which is given as it is typed, and one in the
unit of a siunitx command, which the text leaves out. No gate reads this, nor does `audit`: what
they keep of a paper, a sentence that cites a work, was kept as the reader gives it.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from itertools import pairwise
from typing import TYPE_CHECKING, NamedTuple

from manuscript_guard.text.latex.defined import ACCENTS, Commands, unread

if TYPE_CHECKING:
    from collections.abc import Sequence

    from manuscript_guard.text.latex.structure import Source

#: The signs of which TeX makes one where two touch: hyphens and dashes, and quotation marks.
_ONE_OF_TWO = ("-\N{EN DASH}", "`\N{LEFT SINGLE QUOTATION MARK}",
               "'\N{RIGHT SINGLE QUOTATION MARK}")  # fmt: skip
_NAMED = re.compile(r"\\([A-Za-z@]+)")
#: The empty braces that only end a command's name.
_EMPTY = "{}"


class Plain(NamedTuple):
    """One use of a plain command: its name, where it starts and ends, what it prints round its
    arguments, each text by the place it goes to, and the spaces TeX passes over."""

    name: str
    start: int
    end: int
    texts: tuple[tuple[int, str], ...]
    gone: tuple[int, ...]


def plain_uses(source: Source, commands: Commands, *, cells: bool = False) -> list[Plain]:
    """Each use of a plain command that is read as what it prints, in the order of the file; with
    `cells`, as the reader gives the same words typed in a table's cell."""
    reading = source.reading
    if not reading.commands or not commands:
        return []
    text, masked = unread(source), reading.masked
    maths = sorted((start, end) for start, end, _display in reading.maths)
    starts, units = [start for start, _end in maths], set(reading.in_units)

    def in_a_formula(at: int) -> bool:
        before = bisect_right(starts, at) - 1
        return before >= 0 and at < maths[before][1]

    found = []
    for start, end, name in reading.commands:
        if name not in commands or name in ACCENTS or start in units or in_a_formula(start):
            continue
        if use := _use(text, masked, start, end, commands, name, cells):
            found.append(use)
    return found


def _use(text: str, masked: str, start: int, end: int, commands: Commands, name: str,
         cells: bool) -> Plain | None:  # fmt: skip
    """The use of a command that starts at `start`, its name ending at `end`; None where an
    argument is not in braces, or where TeX joins a line to the next with no space."""
    pieces, spaced = commands.pieces(name), commands.spaces(name)
    if pieces is None or not any(pieces) and not spaced:
        return None  # not known, or it prints its arguments, which are read already
    written = (commands.pieces(name, cell=True) if cells else None) or pieces
    texts, gone = [(start, written[0])], []
    given, after = commands.given(name, text, end)
    if given is None or _touching(text, start, after, commands, given, pieces):
        return None
    at = end
    for (opened, closed), before, piece in zip(given, pieces[:-1], written[1:], strict=True):
        if not _passed(masked, at, opened, gone, before[-1:].isspace()):
            return None
        texts.append((closed - 1, piece))
        at = closed
    if (adds := spaced and commands.spaced_from(text, after)) is None:
        return None
    if given:
        adds_to = adds
    else:
        # The space after a name is no space, but the one xspace puts there may stand for it.
        stands = adds and any(char.isspace() for char in masked[at:after])
        if not stands and not _passed(masked, at, after, gone, pieces[0][-1:].isspace()):
            return None
        adds_to = adds and not stands
    if adds_to:
        where, piece = texts[-1]
        texts[-1] = (where, piece + " ")
    ends = at if given else after + len(_EMPTY) * text.startswith(_EMPTY, after)
    return Plain(name, start, ends, tuple(one for one in texts if one[1]), tuple(gone))


def _touching(text: str, start: int, after: int, commands: Commands,
              given: Sequence[tuple[int, int]], pieces: tuple[str, ...]) -> bool:  # fmt: skip
    """Whether a sign stands beside another of which TeX makes one with it, where what a command
    prints meets what is typed beside it or in its arguments: "\\n-", where `\\n` is "4-"."""
    row = [text[max(start - 1, 0) : start], pieces[0]]
    for (opened, closed), piece in zip(given, pieces[1:], strict=True):
        row += [_first_printed(text, opened + 1, commands) + text[opened + 1 : closed - 1], piece]
    row = [one for one in (*row, _first_printed(text, after, commands)) if one]
    return any(one[-1] in signs and other[0] in signs
               for one, other in pairwise(row) for signs in _ONE_OF_TWO)  # fmt: skip


def _first_printed(text: str, at: int, commands: Commands) -> str:
    """The sign at `at`, or what a command of the paper's own that stands there prints first."""
    named = _NAMED.match(text, at)
    if named is None or named[1] not in commands:
        return text[at : at + 1]
    return (commands.pieces(named[1]) or ("",))[0]


def _passed(masked: str, at: int, to: int, gone: list[int], after_a_space: bool) -> bool:
    """Whether the spaces from `at` to `to`, which TeX passes over, can go: each is added to
    `gone`. A line's end stays, so that each line keeps its number, and is a space that TeX does
    not print, unless one stands before it."""
    for index in range(at, to):
        if masked[index] in "\r\n":
            if not after_a_space:
                return False
        elif masked[index] in " \t":
            gone.append(index)
    return True


__all__ = ["Plain", "plain_uses"]
