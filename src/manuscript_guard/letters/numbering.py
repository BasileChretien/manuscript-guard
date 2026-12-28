"""Which of the numbers in one reviewer's remarks start a point, and which stand inside one.

A number starts a point by its place in the count: the one after the last, its first child
("2.1" after "2"), or a count that starts again. A wrapped line that happens to start with
"12." is no point, nor is a list inside a remark. Each reading that could have gone the other
way carries a doubt, for the person who checks the division.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from manuscript_guard.letters.headings import blank, is_page, lower
from manuscript_guard.letters.labels import FIGURES, Label, indent, is_bullet, labels_of
from manuscript_guard.letters.words import GOES_ON

#: What ends a sentence, or a line that opens a list.
_ENDS = ".!?:;…。！？：；"
_WRAPS = " \t\n*_\"'”’»)]）」』"
#: The most numbers a count may leave out and still go on.
_SKIPPED = 10
_TITLE, _TITLE_WORDS = 60, 6


def ends(line: str) -> bool:
    """Whether a sentence ends with `line`."""
    said = line[-200:].rstrip(_WRAPS)
    return not said or said[-1] in _ENDS


def goes_on(line: str) -> bool:
    """Whether `line` breaks off at a word that wants the next one: "in the legend of Figure"."""
    said = line[-60:].rstrip()
    word = said.rsplit(None, 1)[-1] if said.split() else ""
    return word.casefold() in GOES_ON and not (len(word) == 1 and word.isupper())


def names(line: str) -> bool:
    """Whether `line` breaks off at a name that may want its number, whatever it names: "the
    rationale for Experiment"."""
    said = line[-60:].split()
    return (len(said) > 1 and len(said[-1]) > 1 and said[-1].isalpha() and said[-1].istitle()
            and any(word.islower() for word in said[:-1]))  # fmt: skip


def is_title(line: str) -> bool:
    """Whether `line` reads as the title of what is below it: a few words and no full stop."""
    said = line.strip().strip("*_#=~ ")
    colon = said.endswith((":", "："))
    said = said.rstrip(":： ")
    most = 3 if colon else _TITLE_WORDS
    if not said or len(said) > _TITLE or len(said.split()) > most or said[-1] in _ENDS + ",，、":
        return False
    if not said.isascii() and " " not in said and len(said) > 20:
        return False
    return (any(char.isalpha() for char in said) and not lower(said) and not is_page(line)
            and not is_bullet(line))  # fmt: skip


@dataclass(frozen=True)
class Start:
    """A line that starts a point, by its number."""

    at: int
    label: Label
    doubts: tuple[str, ...]


@dataclass
class Numbers:
    """The points of one stretch of remarks: the lines that start one, the titles over some of
    them, and the lines whose number was left inside a point, with the doubt it leaves."""

    starts: list[Start] = field(default_factory=list)
    titles: list[int] = field(default_factory=list)
    inside: dict[int, str] = field(default_factory=dict)


def follows(last: tuple[int, ...], value: tuple[int, ...]) -> bool:
    """Whether a count goes on from `last` to `value`: 2 to 3, 2.1 to 2.2, 2 to 2.1, 2.3 to 3,
    and 2.3 to 3.1 where nobody wrote the 3."""
    if value == (*last, 1):
        return True
    for depth in range(len(last)):
        up = (*last[:depth], last[depth] + 1)
        if value in (up, (*up, 1)):
            return True
    return False


class _Reader:
    def __init__(self, lines: list[str], *, by_line: bool, before: Sequence[tuple[int, ...]],
                 own: int | None, strict: bool) -> None:  # fmt: skip
        self.lines, self.by_line, self.before, self.own = lines, by_line, before, own
        self.strict = strict
        self.found = Numbers()
        self.labels = [labels_of(line) for line in lines]
        #: The line of words before each, and whether a blank one stands between.
        self.previous: list[int | None] = []
        self.apart: list[bool] = []
        last, apart = None, True
        for at, line in enumerate(lines):
            self.previous.append(last)
            self.apart.append(apart or by_line)
            if blank(line):
                apart = True
            elif not is_page(line):
                last, apart = at, False
        #: Where each number of each style stands last.
        self.last_at = {(label.style, label.value): at
                        for at, readings in enumerate(self.labels) for label in readings}
        self.main: Label | None = None
        self.main_indent = 0
        self.inner: tuple[Label, int] | None = None
        self.letters = self._letters()

    def _letters(self) -> str:
        """The style of the letters that number the points, where letters do: the first number
        is an "a" or an "i", and a "b" or an "ii" comes after it."""
        for at, readings in enumerate(self.labels):
            for label in readings:
                if label.kind == FIGURES:
                    return ""
                if label.value == (1,) and self.last_at.get((label.style, (2,)), -1) > at:
                    return label.style
        return ""

    def read(self) -> Numbers:
        for at, readings in enumerate(self.labels):
            outcome = None
            for label in readings:
                judged = self._judged(at, label)
                if isinstance(judged, Start):
                    outcome = judged
                    break
                outcome = outcome or judged
            if isinstance(outcome, Start):
                self._start(outcome)
            elif outcome:
                self.found.inside[at] = outcome
        return self.found

    def _start(self, start: Start) -> None:
        title = self._title(start.at)
        if title is not None:
            self.found.titles.append(title)
        self.found.starts.append(start)
        self.main, self.main_indent = start.label, indent(self.lines[start.at])
        self.inner = None

    def _title(self, at: int) -> int | None:
        """The line that titles the point at `at`: the one before it, where it reads as a title
        and starts a paragraph or follows a whole sentence."""
        title = self.previous[at]
        if title is None or not is_title(self.lines[title]):
            return None
        if any(label.kind == FIGURES for label in self.labels[title]):
            return None
        if self.found.starts and self.found.starts[-1].at >= title:
            return None
        above = self.previous[title]
        apart = above is None or self.apart[title] or ends(self.lines[above])
        return title if apart else None

    def _judged(self, at: int, label: Label) -> Start | str | None:
        """What the number at `at` is: the start of a point, the doubt that a number left
        inside one carries, or nothing to say."""
        if label.reviewer and label.reviewer != str(self.own):
            return "number-inside"  # "R4.2.1 and later", which named no reviewer
        above = "" if self.apart[at] else self.lines[self.previous[at] or 0]
        wraps = goes_on(above)
        again = self.last_at[label.style, label.value] > at
        if wraps and (again or lower(self.lines[at][label.end :])):
            return "number-inside"
        named = names(above) and self._title(at) is None
        doubts = ("mid-sentence",) if wraps or named else ()
        if self.main is None:
            return self._first(at, label, doubts)
        if label.part and label.part != self.main.part:
            return Start(at, label, doubts)  # "Minor comment 1" after "Major comment 4"
        if self._in_list(at, label):
            return None
        figures = label.kind == FIGURES
        if figures != (self.main.kind == FIGURES):
            return self._opens_list(at, label)
        return self._next(at, label, doubts) or self._again(at, label)

    def _first(self, at: int, label: Label, doubts: tuple[str, ...]) -> Start | str | None:
        if label.kind != FIGURES or self.letters:
            if label.style != self.letters:
                return self._opens_list(at, label)
            return Start(at, label, doubts) if label.value == (1,) else None
        value = label.value
        first = set(value) == {1} or (len(value) == 2 and value == (self.own, 1))
        if first or label.reviewer or any(follows(last, value) for last in self.before):
            return Start(at, label, doubts)
        if self.strict:
            return None
        return Start(at, label, ("number-start",)) if self.apart[at] else "number-inside"

    def _in_list(self, at: int, label: Label) -> bool:
        """Whether the number goes on the list open inside the point."""
        if self.inner is None:
            return False
        last, inset = self.inner
        if label.style != last.style or abs(indent(self.lines[at]) - inset) > 1 or (
            not follows(last.value, label.value)
        ):  # fmt: skip
            return False
        self.inner = (label, inset)
        return True

    def _opens_list(self, at: int, label: Label) -> str | None:
        if set(label.value) != {1}:
            return None
        self.inner = (label, indent(self.lines[at]))
        return "list-inside"

    def _next(self, at: int, label: Label, doubts: tuple[str, ...]) -> Start | None:
        """The start of a point, where the number goes on the count of the points."""
        assert self.main is not None
        value, last = label.value, self.main.value
        same = label.style == self.main.style or len(value) > 1 or len(last) > 1
        if label.reviewer and not follows(last, value):
            return Start(at, label, ("number-skipped" if value > last else "number-again",))
        if follows(last, value):
            if same:
                return Start(at, label, doubts)
            # Written another way, it is the next point only where none is written as they are.
            if set(value) != {1} and self.last_at.get((self.main.style, value), -1) < at:
                return Start(at, label, doubts)
        above = self.previous[at]
        apart = self.apart[at] or above is None or ends(self.lines[above])
        if (same and apart and len(value) == len(last) and value[:-1] == last[:-1]
                and 1 < value[-1] - last[-1] <= _SKIPPED):  # fmt: skip
            return Start(at, label, ("number-skipped",))
        return None

    def _again(self, at: int, label: Label) -> Start | str | None:
        """A number that does not go on the count: one that starts it again, one that opens a
        list inside the point, or one that stands there by chance."""
        assert self.main is not None
        value = label.value
        if set(value) != {1}:
            return None if len(value) > 1 and not self.apart[at] else "number-inside"
        above = self.previous[at]
        titled = self._title(at) is not None
        opened = above is not None and self.lines[above].rstrip(_WRAPS).endswith((":", "："))
        inset = indent(self.lines[at]) > self.main_indent + 1
        if (opened and not titled) or inset or not (self.apart[at] or titled):
            return self._opens_list(at, label)
        if label.style != self.main.style:
            last = self.main.value
            after = (*last[:-1], last[-1] + 1)
            back = self.last_at.get((self.main.style, after), -1) > at
            on = self.last_at.get((label.style, (*value[:-1], 2)), -1) > at
            if back or not (on or titled):
                return self._opens_list(at, label)
        return Start(at, label, () if titled else ("number-again",))


def read(lines: list[str], *, by_line: bool = False, before: Sequence[tuple[int, ...]] = (),
         own: int | None = None, strict: bool = False) -> Numbers:  # fmt: skip
    """The points that numbers start among `lines`. `by_line` says that each line is a whole
    paragraph; `before` is where a count that may go on here stood, and `own` the reviewer's
    number, for a count that starts "2.1" because the reviewer is the second. A `strict` count
    starts at 1: before a letter's first reviewer, "17." is a date's."""
    return _Reader(lines, by_line=by_line, before=before, own=own, strict=strict).read()
