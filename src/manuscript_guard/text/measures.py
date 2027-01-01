"""The measures a sentence gives: each number with its unit, whether it is the least or the most,
and whether it is a width or a height.

"Three to five bullet points of at most 85 characters" gives three: at least 3 items, at most 5
items, and at most 85 characters. What a model proposes of a journal's box or figure has one name
for each of those (`journal_block_words`), and a number that stands in the page's words in another
unit, or on the other side, is that of another rule.

It reads English, and takes a unit, a side or an axis only where the words name it. Each is None
where they do not, and who asks decides whether that will do.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace

from manuscript_guard.literature.sources import normalise

LEAST, MOST = "least", "most"
WIDTH, HEIGHT = "width", "height"
CHARACTERS, WORDS, ITEMS, LABELS = "characters", "words", "items", "labels"
PIXELS, DPI, POINTS, MM, MB = "pixels", "dpi", "points", "mm", "mb"


@dataclass(frozen=True)
class Measure:
    #: In the unit named, whatever the page writes it in: 3.5 inches are 88.9 `MM`.
    value: float
    unit: str | None
    side: str | None
    axis: str | None
    #: How near another number has to be to be this one. An inch is 25.4 mm, and a journal that
    #: gives both rounds one of them.
    near: float
    #: What its sentence says between the number before it and it, and from it to the next.
    before: str
    after: str
    #: All that its sentence says before it and after it, with the numbers that stand there.
    opening: str
    closing: str
    #: Where it stands in the words as they are read, in small letters.
    at: int
    end: int

    def is_(self, number: float) -> bool:
        return abs(self.value - number) <= self.near


_COUNTS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty",
]  # fmt: skip
#: A space that sets off a number's thousands: "10 000 KB". Two cells of a table read as one number
#: then, "300 500 dpi", which is no value of a rule: better than the 300 of "2 300 pixels". A longer
#: row of them stays one of cells: "300 500 1000 dpi".
_KEPT_TOGETHER = re.compile("(?<![0-9.,])(?<![0-9] )"
                            "([1-9][0-9]{0,2})[ \u00a0\u2009\u202f]([0-9]{3})"
                            "(?:[ \u00a0\u2009\u202f]([0-9]{3}))?(?![0-9]|[., ][0-9])")  # fmt: skip
_NUMBER = re.compile(
    r"(?<![a-z0-9.,])(?:(?P<thousands>[0-9]{1,3}(?:,[0-9]{3})+)"
    r"|(?P<digits>[0-9]+(?:\.[0-9]{1,3}|,[0-9]{1,2})?)"
    rf"|(?P<word>{'|'.join(sorted(_COUNTS, key=len, reverse=True))})(?![a-z]))(?![0-9])"
)
#: Nor are those of "two-column figures" and "a 3-panel figure": they say which, and not how many.
_WHICH = re.compile(r"-(?:column|panel|part|fold|page|sided|dimensional|way)s?\b")
#: A ratio's numbers are no measures: "16:9".
_RATIO = re.compile(r"[0-9.]+ ?: ?[0-9.]+(?! ?[a-z])")
#: Each unit as it is written, with how many of its own one of it is. "Key points" are items, and
#: "points" alone the size of a letter.
_UNITS: tuple[tuple[str, str, float], ...] = (
    (DPI, r"d\.?p\.?i|p\.?p\.?i|(?:dots|pixels) ?(?:per|/) ?inch", 1),
    (DPI, r"(?:dots|pixels) ?(?:per|/) ?(?:cm|centimet(?:re|er))", 2.54),
    (ITEMS, r"(?:bullet(?:ed)?|key|main|short|take-?home)[ -](?:points?|messages?|sentences?)"
            r"|bullets?|highlights?|items?|statements?|sentences?|messages?", 1),
    (CHARACTERS, r"characters?|chars?", 1),
    (WORDS, r"words?", 1),
    (LABELS, r"labels?", 1),
    (PIXELS, r"pixels?|px", 1),
    (POINTS, r"points?|pts?", 1),
    (MM, r"mm|millimet(?:re|er)s?", 1),
    (MM, r"cm|centimet(?:re|er)s?", 10),
    (MM, r"inch(?:es)?|(?<=[0-9])in|in(?= (?:wide|high|tall|deep|or|and|x|by)\b| ?[),;.]|$)", 25.4),
    (MM, r"picas?", 25.4 / 6),
    (MB, r"mb|megabytes?", 1),
    (MB, r"kb|kilobytes?", 0.001),
    (MB, r"gb|gigabytes?", 1000),
)
#: Those that a page gives to a tenth, and a profile as a whole number of its own.
_ROUNDED = (25.4, 25.4 / 6, 2.54)
_UNIT = re.compile("|".join(
    rf"(?P<u{at}>(?<![a-z])(?:{form})(?![a-z]))" for at, (_unit, form, _each) in enumerate(_UNITS)
))  # fmt: skip
#: What stands between a unit and its number where the unit is first: "Characters per line: 85".
_THEN_ITS_NUMBER = re.compile(
    r"[^a-z0-9]*(?:(?:is|are|of|per [a-z]+|allowed|permitted|maximum|minimum|max|min|no more than"
    r"|at most|at least|up to)[^a-z0-9]*)*\Z"
)

_MORE = r"(?:more|greater|larger|bigger|longer|higher|wider|taller|thicker|heavier) than|exceed\w*"
_LESS = r"(?:less|fewer|smaller|lower|thinner|shorter|narrower|lighter) than"
_BEFORE = re.compile(
    r"(?P<least>\bat (?:the )?least\b|\bminim(?:um|al)\b|\bmin\b|\u2265|>=)"
    r"|(?P<most>\bat (?:the )?most\b|\bup to\b|\bmaxim(?:um|al)\b|\bmax\b|\bwithin\b|\u2264|<="
    r"|\blimit(?:ed)?(?: is| are| of| to|:)|\bas many as\b)"
    rf"|(?P<more>\b(?:{_MORE})\b|(?:\b(?:over|above|beyond)|>) ?\Z)"
    rf"|(?P<less>\b(?:{_LESS})\b|(?:\b(?:under|below)|<) ?\Z)"
)
#: A side that is said after its number. "Maximum" is one where its sentence, or the part of it,
#: ends there; where a number follows it is of that one. `_NEXT` marks where a number follows.
_NEXT = "\0"
_AFTER = re.compile(
    r"\bor (?:(?P<least>more|greater|higher|larger|above|over|better|wider)"
    r"|(?P<most>less|fewer|smaller|lower|under|below|shorter))\b(?! than)"
    r"|\b(?:(?P<least2>minimum|min|at (?:the )?least)|(?P<most2>maximum|max|at (?:the )?most))"
    r"(?= ?[.,;:)]| (?:at|and|or|for|in|per|wide|high)\b| ?\Z)"
)
_NOT = re.compile(r"\b(?:not|no|never|cannot|nor|neither|without|avoid|reject\w*|refus\w*)\b|n't\b")
#: Where a sentence ends, and where what it says not to do does.
_STOP = re.compile(r"[;!?\u2022]|\.(?= |\Z)")
_TURN = re.compile(r"[;:!?\u2022]|\.(?= |\Z)|\bbut\b")

_RANGE = re.compile(r" ?(?:-|to|up to) ?\Z")
_JOINED = re.compile(r" ?(?:-|/|,|x|by|,? ?(?:to|and|or|and/or)|,? ?up to) ?\Z")
_BY = re.compile(r"[^0-9]{0,14}? ?\b(?:x|by) ?\Z| ?x ?\Z")
_WIDE = re.compile(r"\bwid(?:e|er|th|ths)\b|\bnarrower\b|\bcolumns?\b|(?<![a-z])w(?![a-z])")
_HIGH = re.compile(
    r"\bhigh\b|\bhigher than\b|\bheights?\b|\btall(?:er)?\b|\bdeep(?:er)?\b|\bdepth\b"
    r"|(?<![a-z])h(?![a-z])"
)
_HIGH_FIRST = re.compile(r"\bh(?:eight|igh)? ?(?:x|by) ?w(?:idth|ide)?\b")
_PART = re.compile(r",|\band\b")


#: A part of an inch as a page writes one: "3 1/2", "3\u00bd", "3-1/2".
_PART_OF_ONE = re.compile(r"(?<![0-9/.,])(?:([0-9]{1,3})[ \u00a0\u2009\u202f-]?)?"
                          r"(?:([\u00bc-\u00be\u2153-\u215e])"
                          r"|(?<![0-9])([1-9][0-9]?)/(2|3|4|8|16))(?![0-9/])")  # fmt: skip


def with_parts(text: str) -> str:
    """The text with each number that has a part of one as a decimal: "3 1/2" is "3.5"."""
    return _PART_OF_ONE.sub(_as_a_decimal, text)


def _as_a_decimal(found: re.Match[str]) -> str:
    part = unicodedata.numeric(found[2]) if found[2] else int(found[3]) / int(found[4])
    return f"{int(found[1] or 0) + part:.3f}".rstrip("0").rstrip(".")


def _with_commas(found: re.Match[str]) -> str:
    return ",".join(group for group in found.groups() if group)


def measures(words: str) -> tuple[Measure, ...]:
    """The measures of `words`, in their order."""
    whole = _KEPT_TOGETHER.sub(_with_commas, with_parts(words))
    text = normalise(whole).lower().replace("\u00d7", "x")
    ratios = [one.span() for one in _RATIO.finditer(text)]
    numbers = [one for one in _NUMBER.finditer(text)
               if not any(start <= one.start() < end for start, end in ratios)
               and not _WHICH.match(text, one.end())]  # fmt: skip
    found: list[Measure] = []
    for at in reversed(range(len(numbers))):  # the last first: one may have the next one's unit
        start = numbers[at - 1].end() if at else 0
        stop = numbers[at + 1].start() if at + 1 < len(numbers) else None
        found.insert(0, _measure(text, numbers[at], start, stop, found[0] if found else None))
    return tuple(_in_a_row(_by_pairs(text, _in_the_unit_before(text, found)), text))


def _measure(text: str, one: re.Match[str], start: int, stop: int | None,
             following: Measure | None) -> Measure:  # fmt: skip
    """One number, between the one that ends at `start` and the one that begins at `stop`."""
    opens = max((mark.end() for mark in _STOP.finditer(text[: one.start()])), default=0)
    before = text[max(start, opens) : one.start()]
    after = text[one.end() : stop]
    ends = _STOP.search(after)
    after = after[: ends.start()] if ends else after
    joined = following is not None and not ends and _JOINED.match(after) is not None
    unit = _UNIT.search(text, one.end(), one.end() + len(after))
    if unit is None and not joined:
        unit = next((mark for mark in _UNIT.finditer(before)
                     if _THEN_ITS_NUMBER.match(before, mark.end())
                     # what stands right after the number before is that one's
                     and (start <= opens or before[: mark.start()].strip(" -"))), None)  # fmt: skip
    name, each = _named(unit)
    if joined and following is not None:
        name, each = following.unit, _each(text, following)
    said = after + (_NEXT if stop is not None and not ends else "")
    side = _said_before(text, one.start(), before, after, start > 0)
    if side is None and not joined:
        side = _said_after(said)
    rest = _STOP.search(text, one.end())
    return Measure(
        _value(one) * each, name, side, _axis(before, "" if joined else after, start > 0),
        0.5 if each in _ROUNDED else 1e-6, before, after, text[opens : one.start()],
        text[one.end() : rest.start() if rest else None], one.start(), one.end())  # fmt: skip


def _value(one: re.Match[str]) -> float:
    if one["word"]:
        return float(_COUNTS.index(one["word"]))
    if one["thousands"]:
        return float(one["thousands"].replace(",", ""))
    return float(one["digits"].replace(",", "."))


def _named(unit: re.Match[str] | None) -> tuple[str | None, float]:
    if unit is None or unit.lastgroup is None:
        return None, 1
    name, _form, each = _UNITS[int(unit.lastgroup[1:])]
    return name, each


def _each(text: str, one: Measure) -> float:
    """How many of its unit one of what follows the number is: 10 for a number of centimetres."""
    return _named(_UNIT.search(text, one.end, one.end + len(one.after)))[1]


def _said_before(text: str, at: int, before: str, after: str, had: bool) -> str | None:
    """The side that the words before a number give it, the last they name. "Not more than" is a
    most, and so is "files larger than 10 MB are not accepted". `had` is whether a number stands
    before it, whose own side is none of this one's: "300 dpi or more, 10 MB"."""
    own = _AFTER.sub(lambda mark: " " if before[mark.end() :].strip() else mark[0],
                     before) if had else before  # fmt: skip
    for found in reversed([*_BEFORE.finditer(own)]):
        if found.lastgroup in (LEAST, MOST):
            return found.lastgroup
        opens = max((mark.end() for mark in _TURN.finditer(text[:at])), default=0)
        negated = _NOT.search(text[opens:at]) or _NOT.search(after)
        return MOST if (found.lastgroup == "more") == bool(negated) else LEAST
    return None


def _said_after(after: str) -> str | None:
    found = _AFTER.search(after)
    if found is None or found.lastgroup is None:
        return None
    return found.lastgroup.rstrip("2")


def _axis(before: str, after: str, had: bool) -> str | None:
    """Whether a number is a width or a height: as the words after it say, or else those before. Of
    those before, where another number stands before them, what follows a comma or an "and"."""
    if had:
        cut = _PART.search(before)
        before = before[cut.end() :] if cut else ""
    for text, last in ((_PART.split(after)[0], False), (before, True)):
        marks = sorted([(one.start(), WIDTH) for one in _WIDE.finditer(text)]
                       + [(one.start(), HEIGHT) for one in _HIGH.finditer(text)])  # fmt: skip
        if marks:
            return marks[-1 if last else 0][1]
    return None


def _in_the_unit_before(text: str, found: list[Measure]) -> list[Measure]:
    """The same, where a number in digits that has no unit has that of the one before it in its
    sentence: "300 dpi for photographs, 600 for mixed art"."""
    made: list[Measure] = []
    for one in found:
        last = made[-1] if made else None
        if (one.unit is None and last is not None and last.unit and text[one.at].isdigit()
                and not _STOP.search(text[last.end : one.at])):  # fmt: skip
            each = _each(text, last)
            one = replace(one, unit=last.unit, value=one.value * each, near=last.near)
        made.append(one)
    return made


def _by_pairs(text: str, found: list[Measure]) -> list[Measure]:
    """The same, the two numbers of a range as its least and its most, and those of "A x B" as the
    width and the height, or the other way round where the words say so."""
    made = list(found)
    for at in range(len(made) - 1):
        one, two = made[at], made[at + 1]
        between = text[one.end : two.at]
        if _BY.match(between):
            axes = (HEIGHT, WIDTH) if _HIGH_FIRST.search(text) else (WIDTH, HEIGHT)
            made[at] = replace(one, axis=axes[0])
            made[at + 1] = replace(two, axis=axes[1], side=two.side or one.side)
        elif one.unit == two.unit and (
            _RANGE.match(between)
            or (between == " and " and re.search(r"\bbetween \Z", text[: one.at]))
        ):
            sides = (LEAST, MOST) if one.side is None else (one.side, one.side)
            made[at] = replace(one, side=sides[0], axis=two.axis)
            made[at + 1] = replace(two, side=sides[1])
    return made


def _in_a_row(found: list[Measure], text: str) -> list[Measure]:
    """The same, an axis that is said once being that of each number in a row: "85 mm or 170 mm
    wide", "widths of 85 or 170 mm"."""
    made = list(found)
    backwards = [(at, at + 1) for at in reversed(range(len(made) - 1))]
    for at, other in [*backwards, *((two, one) for one, two in reversed(backwards))]:
        first, second = sorted((at, other))
        between = _UNIT.sub("", text[made[first].end : made[second].at], count=1)
        if made[at].axis is None and _JOINED.match(between.replace("  ", " ")):
            made[at] = replace(made[at], axis=made[other].axis)
    return made


__all__ = ["CHARACTERS", "DPI", "HEIGHT", "ITEMS", "LABELS", "LEAST", "MB", "MM", "MOST", "PIXELS",
           "POINTS", "WIDTH", "WORDS", "Measure", "measures", "with_parts"]  # fmt: skip
