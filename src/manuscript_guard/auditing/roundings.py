"""The numbers of the outputs a number the paper prints may be a rounding of (#839).

A paper prints fewer places than its analysis stored, "3.8" for 3.84 and "52%" for 51.6, and
that is printing, not a defect. The relation is the one the Abstract against Results takes
for a rounding (`abstract.coarser`), at the places the paper prints: 3.84 is printed as 3.8
and as 4, and neither as 3.80 nor as 3.9.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from manuscript_guard.auditing.abstract import _decimal, agree

#: A number of the outputs as `audit.normalise_number` writes one a rounding is looked for
#: in: with a decimal place, or of an exponent that keeps its digits, "3.12e-05". The normal
#: form strips the zero of another, so 7.3e-10 is written "7e-1" (round 1 of #842), and a
#: text too long for it keeps any exponent and any number of digits, however large.
_STORED = re.compile(r"-?[0-9]+(?:\.[0-9]{1,999}|(?:\.[0-9]+)?e-0[1-9])")
#: An en dash typed for a minus, as the normal form reads it.
_DASHED = re.compile("^\N{EN DASH}(?=\\.?[0-9])")


@dataclass(frozen=True)
class Roundings:
    """The outputs' numbers that hold a decimal place, from the least. A number of the paper
    is looked for among those near it: writing every form of every number out took a folder
    of CSVs at full precision minutes."""

    values: tuple[Decimal, ...] = ()
    places: tuple[int, ...] = ()
    printed: tuple[str, ...] = ()
    #: The most places one of them has: a number with as many is a rounding of none.
    most: int = 0

    @classmethod
    def of(cls, values: Iterable[str]) -> Roundings:
        """From the outputs' numbers as `audit.normalise_number` writes them."""
        read = ((_decimal(value), value) for value in values if _STORED.fullmatch(value))
        kept = sorted((found[0], found[1], value) for found, value in read
                      if found is not None)  # fmt: skip
        if not kept:
            return cls()
        return cls(*zip(*kept, strict=True), most=max(places for _value, places, _as in kept))

    def holds(self, printed: str) -> bool:
        """Whether a number the paper prints, as it prints it, is a rounding of one of the
        outputs' that has more places than it."""
        return self.nearest(printed) is not None

    def nearest(self, printed: str) -> str | None:
        """The nearest of those it is a rounding of."""
        printed = _DASHED.sub("-", printed)
        read = _decimal(printed)
        if read is None or read[1] >= self.most:
            return None
        value, places = read
        if not self.values[0] - 1 < value < self.values[-1] + 1:
            return None  # and a number of absurd size is never reckoned with
        # Half a unit of its own last place, and of that of a number with one place more.
        reach = Decimal(5).scaleb(-places - 1) + Decimal(5).scaleb(-places - 2)
        after = bisect_left(self.values, value)
        before = after - 1
        while True:
            # Outwards from it, the nearer of the two sides first: the first that agrees.
            below = value - self.values[before] if before >= 0 else reach + 1
            above = self.values[after] - value if after < len(self.values) else reach + 1
            if min(below, above) > reach:
                return None
            if below < above:
                at, before = before, before - 1
            else:
                at, after = after, after + 1
            if self.places[at] > places and agree(printed, self.printed[at]):
                return self.printed[at]
