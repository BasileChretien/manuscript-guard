"""The numbers of the outputs a number the paper prints may be a rounding of (#839).

A paper prints fewer places than its analysis stored, "3.8" for 3.84 and "52%" for 51.6, and
that is printing, not a defect. The relation is the one the Abstract against Results takes
for a rounding (`abstract.coarser`), at the places the paper prints: 3.84 is printed as 3.8
and as 4, and neither as 3.80 nor as 3.9.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from manuscript_guard.auditing.abstract import _decimal, agree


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
        read = ((_decimal(value), value) for value in values)
        kept = sorted((found[0], found[1], value) for found, value in read
                      if found is not None and found[1] > 0)  # fmt: skip
        if not kept:
            return cls()
        return cls(*zip(*kept, strict=True), most=max(places for _value, places, _as in kept))

    def holds(self, printed: str) -> bool:
        """Whether a number the paper prints, as it prints it, is a rounding of one of the
        outputs' that has more places than it."""
        read = _decimal(printed)
        if read is None or read[1] >= self.most:
            return False
        value, places = read
        if not self.values[0] - 1 < value < self.values[-1] + 1:
            return False  # and a number of absurd size is never reckoned with
        # Half a unit of its own last place, and of that of a number with one place more.
        reach = Decimal(5).scaleb(-places - 1) + Decimal(5).scaleb(-places - 2)
        at = bisect_left(self.values, value - reach)
        while at < len(self.values) and self.values[at] <= value + reach:
            if self.places[at] > places and agree(printed, self.printed[at]):
                return True
            at += 1
        return False
