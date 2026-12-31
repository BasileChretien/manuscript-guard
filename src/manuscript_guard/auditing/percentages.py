"""The proportions of the outputs a percentage the paper prints may be one of (#888).

An analysis stores a proportion, 0.382, and its paper prints "38%". No unit of the outputs is
read, so 0.382 may as well be 0.382%: what is found so is found apart, named for what it is and
not counted by `--strict` (the author, 2026-11-30). Only where the paper types the percent sign
against the number or a space from it, and only among the numbers stored from 0 to 1.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from manuscript_guard.auditing.abstract import _decimal
from manuscript_guard.auditing.roundings import _STORED, Roundings
from manuscript_guard.text.east_asian import folded

#: A percent sign closing a number's text, before what a paper sets behind a value.
_CLOSES = re.compile(r"%[^0-9A-Za-z%]*$")
#: What a LaTeX percentage stands after in plain text: a word of two letters or more, with its
#: punctuation, and a space or a tie; a bracket after one or after a number, "12 (38\%)"; or a
#: table's cell. LaTeX prints a number closed up to what stands before its markup, the 3 of
#: "3{,}8" and of "$3 \cdot 8$" and the minus of "$-\,8$", in more spellings than can be named
#: (rounds 2 to 4 of #914; the author, 2026-12-01).
_PLAIN = re.compile(
    r"(?:(?<=[\s~(\[])[^\W\d_]{2,}(?:['\u2019-][^\W\d_]+)*[,;:.]?[\s~]+[(\[]?"
    r"|[0-9][\s~]+[(\[]|(?<!\\)&[ \t~]+[(\[]?)\Z"
)
#: How far back it is looked for: a long word, with the spaces after it.
_WITHIN = 80
#: What a number may stand after in other text, its markup between.
_ALONE_AFTER = " \t\n\r\u00a0\u2009\u202f([{=:"
#: One a space from it, as ISO 80000 sets it: an ordinary, no-break, thin or narrow space, or
#: TeX's, whose backslashes the masked text writes as NULs, few of them. A mask's are more.
#: The emphasis of the number may close before it.
_SPACED = re.compile("[*_]{0,3}\x00{0,2}[ \u00a0\u2009\u202f]?\x00{0,2}%(?![0-9A-Za-z])")


def typed_after(text: str, hidden: str, end: int) -> bool:
    """Whether a percent sign closes the number `text`, which ends at `end` of the masked
    text: a LaTeX comment's is blank there."""
    return bool(_CLOSES.search(folded(text)) or _SPACED.match(hidden, end))


def stands_alone(text: str, hidden: str, start: int, latex: bool) -> bool:
    """Whether the number that starts at `start` may be read alone, nothing closed up before it:
    in LaTeX only in plain text, its comments aside, and elsewhere after no markup set against
    a word or a number."""
    if latex:
        since = max(0, start - _WITHIN)
        # A slice that opens the text opens on no word: a command's name cut in two is none.
        found = _PLAIN.search(text[since:start])
        return found is not None and hidden[since + found.start()] != "\x00"
    at = start - 1
    while at >= 0 and hidden[at] == "\x00":
        at -= 1
    return not 0 <= at < start - 1 or hidden[at] in _ALONE_AFTER


@dataclass(frozen=True)
class Percentages:
    """Each number of the outputs from 0 to 1 a hundred times over, with the number stored."""

    stored: dict[str, str] = field(default_factory=dict)
    roundings: Roundings = field(default_factory=Roundings)

    @classmethod
    def of(cls, values: Iterable[str]) -> Percentages:
        """From the outputs' numbers as `audit.normalise_number` writes them."""
        stored: dict[str, str] = {}
        for value in sorted(values):
            if value not in ("0", "1") and not _STORED.fullmatch(value):
                continue
            read = _decimal(value)
            if read is not None and 0 <= read[0] <= 1:
                stored[format((read[0] * 100).normalize(), "f")] = value
        return cls(stored, Roundings.of(stored))

    def proportion(self, printed: str) -> str | None:
        """The stored number a percentage the paper prints is a hundred times, as it stands
        or as a rounding; None where there is none."""
        if "," in printed:
            return None  # a decimal comma: no percentage of 100 at most has thousands
        read = _decimal(printed)
        if read is None or not 0 <= read[0] <= 100 or read[1] > 20:
            return None  # and one of more places than the arithmetic keeps is of none
        found = format(abs(read[0]).normalize(), "f")
        if found not in self.stored:
            nearest = self.roundings.nearest(printed)
            return None if nearest is None else self.stored[nearest]
        return self.stored[found]


@dataclass(frozen=True)
class Worth:
    """How much a percentage found so is worth: the share of all of them that would be."""

    whole: float
    one_decimal: float

    def verdict(self) -> str:
        if self.one_decimal > 0.5:
            return ("A percentage found so means almost nothing here, whole or of one decimal. "
                    "Check those by hand.")  # fmt: skip
        if self.whole > 0.5:
            said = "A whole percentage found so means almost nothing here. Check those by hand."
            weak = " One of one decimal is weak evidence." if self.one_decimal > 0.2 else ""
            return said + weak
        if self.whole > 0.2:
            also = ", and so is one of one decimal" if self.one_decimal > 0.2 else ""
            return f"A whole percentage found so is weak evidence{also}."
        return "Percentages found so carry real information in this project."


def measure(percentages: Percentages) -> Worth:
    """Over every whole percentage from 1% and every one of one decimal from 0.1%."""

    def share(printed: list[str]) -> float:
        return sum(percentages.proportion(one) is not None for one in printed) / len(printed)

    return Worth(share([str(n) for n in range(1, 101)]),
                 share([f"{n / 10:.1f}" for n in range(1, 1000)]))  # fmt: skip
