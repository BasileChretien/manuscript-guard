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

#: A percent sign closing a number's text, before what a paper sets behind a value.
_CLOSES = re.compile(r"%[^0-9A-Za-z%]*$")
#: A decimal's whole part and its mark, before a number its braces cut it from: LaTeX's "3{,}8"
#: is the atoms 3 and 8, its braces NULs in the masked text.
_CUT_FROM = re.compile(r"[0-9]\x00{0,4}[.,]\x00{0,4}\Z")
#: One a space from it, as ISO 80000 sets it: an ordinary, no-break, thin or narrow space, or
#: TeX's, whose backslashes the masked text writes as NULs, few of them. A mask's are more.
#: The emphasis of the number may close before it.
_SPACED = re.compile("[*_]{0,3}\x00{0,2}[ \u00a0\u2009\u202f]?\x00{0,2}%(?![0-9A-Za-z])")


def typed_after(text: str, hidden: str, end: int) -> bool:
    """Whether a percent sign closes the number `text`, which ends at `end` of the masked
    text: a LaTeX comment's is blank there."""
    return bool(_CLOSES.search(text) or _SPACED.match(hidden, end))


def cut_short(hidden: str, start: int) -> bool:
    """Whether the number that starts at `start` is the decimals of one cut before it."""
    return bool(_CUT_FROM.search(hidden[max(0, start - 10) : start]))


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
            return "A whole percentage found so is weak evidence."
        return "Percentages found so carry real information in this project."


def measure(percentages: Percentages) -> Worth:
    """Over every whole percentage from 1% and every one of one decimal from 0.1%."""

    def share(printed: list[str]) -> float:
        return sum(percentages.proportion(one) is not None for one in printed) / len(printed)

    return Worth(share([str(n) for n in range(1, 101)]),
                 share([f"{n / 10:.1f}" for n in range(1, 1000)]))  # fmt: skip
