"""Where a paper says its tests are one-sided, and whether a P is what a one-sided test gives:
what makes a P that does not follow from its statistic something to ask the author rather than
a finding (Basile, 2026-12-02, "Ask the author"; as decision 31 has an adjusted P,
`stats/adjusted.py`).

* **A one-sided statement** is "one-sided" or "one-tailed" (`reported.SIDED`: "1-sided",
  "onesided", the hyphen a PDF loses, and a hyphen of any kind), in a clause that names a test
  (`TESTED`: a test, a P, a hypothesis, a comparison, a contrast, an alpha, a threshold,
  significance), with no word of negation in it (`adjusted.negated`), not after "rather than"
  or "instead of", no "two-sided" or "two-tailed" beside it (`_TWO_SIDED`: "two-tailed tests
  were used, since one-tailed tests inflate error"), and no word of Bayes (`BAYES`), whose
  one-sided factors give no P; and in a sentence that reports neither a statistic nor a P
  given with "=" (`_OWN`; rounds 1 and 2 of #930), since "by a one-tailed test, t(20) =
  2.00" and "r(48) = .30, one-tailed p = .02" speak of that test, and to call one test so
  says the rest are not; a threshold given with any sign but "=", "significance was set at
  P < .05 (one-tailed)", is the paper's, and so is one test's P given so (DESIGN.md, Known
  gaps).
  Read as exact words, with no scoring; a
  clause ends at `;`, `:` and the sentence's end. A match that is none is passed over, and the
  search goes on after it. The test's own sentence saying so is read already, and the test not
  judged (`reported.QUIET`).
* **A one-sided P** (`fits`) is half the two-sided one, or 1 less that half where the effect
  went the other way. Both are read over every value the printed digits allow, of a P given
  with "=" and to two decimals at least; of a t or a z, or of the F or the chi-squared on one
  degree of freedom that is the square of one, which has no direction, so only its half.
"""

from __future__ import annotations

import re

from manuscript_guard.said import say
from manuscript_guard.stats.adjusted import (
    _NEGATION_END,
    Said,
    _clause,
    _ends,
    negated,
    quoted,
)
from manuscript_guard.stats.reported import (
    _P,
    _SIGNS,
    _STATISTIC,
    SIDED,
    Reported,
    Verdict,
    _places,
    _shown,
)

#: "One-sided" in each of the ways it is written.
ONE_SIDED = re.compile(rf"\b(?:{SIDED})\b", re.IGNORECASE)
#: What a clause names for its "one-sided" to be a test's.
TESTED = re.compile(
    r"\b(?:tests?|tested|testing|p(?:[-\s]?values?)?|hypothes[ei]s|comparisons?|contrasts?"
    r"|alpha|thresholds?|significan(?:ce|t))\b|\N{GREEK SMALL LETTER ALPHA}",
    re.IGNORECASE,
)
#: What says the test is Bayesian: its one-sided factor is no P. "BF10", "BF01", "BF+0" are a
#: Bayes factor; "BFI", an inventory, is none.
BAYES = re.compile(r"(?i:\bBayes\w*)|\bBF(?![A-Za-z])")
#: What before "one-sided" says the tests were not.
_RATHER = re.compile(r"\b(?:rather\s+than|instead\s+of)\s+(?:(?:an?|the|any)\s+)?\Z",
                     re.IGNORECASE)  # fmt: skip
#: What beside "one-sided" in its clause says the tests are two-sided.
_TWO_SIDED = re.compile(
    r"\b(?:two|2)(?:[-\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{EN DASH}]\s?|\s)?(?:sided|tailed)\b",
    re.IGNORECASE,
)
#: The signs read as one test's own P, not a threshold: "p = .02", not "P < .05". A threshold
#: given with "=" is read as a test's, and a test's P given as a bound as a threshold
#: (DESIGN.md, Known gaps).
_OWN = frozenset({"="})
#: No mark: a clause it ends is the sentence.
_NO_MARK = re.compile(r"(?!)")
#: The width of the range a P printed to two decimals stands for, a little over: one printed
#: to fewer stands for too much to be half of anything.
_TWO_DECIMALS = 0.0101

HALF, REVERSED = "half", "reversed"


def one_sided_tests(text: str, *, lines: bool = False,
                    cuts: tuple[int, ...] = ()) -> Said | None:  # fmt: skip
    """The first statement in `text` that its tests are one-sided, quoted in its sentence;
    None where there is none. `lines` and `cuts` as `adjusted.adjustment` has them."""
    ends = _ends(text, lines, cuts)
    for found in ONE_SIDED.finditer(text):
        low, high = _clause(text, found, ends, _NEGATION_END)
        before = text[low : found.start()]
        if negated(before, text[found.end() : high]) or _RATHER.search(before):
            continue
        if _TWO_SIDED.search(text, low, high):
            continue
        if not TESTED.search(text, low, high) or BAYES.search(text, low, high):
            continue
        sentence = _clause(text, found, ends, _NO_MARK)
        own = any(_SIGNS.get(p.group("sign")) in _OWN for p in _P.finditer(text, *sentence))
        if not own and not _STATISTIC.search(text, *sentence):
            return Said(found.start(), quoted(text, found, lines=lines, cuts=cuts))
    return None


def fits(test: Reported, verdict: Verdict) -> str | None:
    """What a P off its statistic is of the two-sided one: `HALF` of it, `REVERSED`, 1 less
    that half, or None."""
    if test.sign != "=" or verdict.reported_high - verdict.reported_low > _TWO_DECIMALS:
        return None
    directed = test.kind in ("t", "z")
    if not directed and test.df[:1] != ("1",):
        return None
    if _meets(verdict, verdict.low / 2, verdict.high / 2):
        return HALF
    if directed and _meets(verdict, 1 - verdict.high / 2, 1 - verdict.low / 2):
        return REVERSED
    return None


def _meets(verdict: Verdict, low: float, high: float) -> bool:
    """Whether the P stated and the range from `low` to `high` meet."""
    return low <= verdict.reported_high and verdict.reported_low <= high


def asked_one_sided(test: Reported, verdict: Verdict, said: str) -> str:
    """The question asked of a P a one-sided test gives, in a paper that says `said`, its
    statement quoted with its place: '("...", line 12)'."""
    places = _places(test)
    low, high = _shown(verdict.low, places), _shown(verdict.high, places)
    gives = low if low == high else say("{low} to {high}", low=low, high=high)
    return say("The paper says tests are one-sided {said}. P {sign} {p} is 1 less half the "
               "{gives} that {statistic} gives two-sided. Is it a one-sided P, the effect going "
               "the other way? If not, check the statistic and the P against the analysis."
               if fits(test, verdict) == REVERSED else
               "The paper says tests are one-sided {said}. P {sign} {p} is half the {gives} that "
               "{statistic} gives two-sided. Is it a one-sided P? If not, check the statistic "
               "and the P against the analysis.",
               said=said, sign=test.sign, p=test.p, gives=gives,
               statistic=test.written)  # fmt: skip


#: How a question on a P a one-sided test may explain is answered (`asked_one_sided`).
ASK_ONE_SIDED_HINT = ("if it is a one-sided P, say so beside the test (\"one-sided P = ...\"): a "
                      "test its sentence calls one-sided is not recomputed. If not, the "
                      "statistic or the P is misprinted, or the two come from different analyses")


def referee_one_sided(described: str, said: str) -> str:
    """The same question as a referee's draft says it, naming the author and no answer to
    type."""
    return say("{described}; the paper says tests are one-sided {said}, and the P is what a "
               "one-sided test gives: the author is asked whether it is a one-sided P.",
               described=described, said=said)  # fmt: skip


__all__ = ["ASK_ONE_SIDED_HINT", "BAYES", "HALF", "ONE_SIDED", "REVERSED", "TESTED",
           "asked_one_sided", "fits", "one_sided_tests", "referee_one_sided"]  # fmt: skip
