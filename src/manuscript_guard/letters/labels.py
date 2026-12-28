"""The number a line of a letter starts with: "3.", "(3)", "Comment 3:", "R1.3", "iii)".

A line is read for what its number would be, and no more: whether it starts a point is for
`numbering`, which reads it among the others. A letter may be a Roman numeral too, so a line
can have two readings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from manuscript_guard.letters import words
from manuscript_guard.letters.headings import folded, lower

#: The marks before a number, read once and not by each pattern: a line of asterisks would take
#: each the square of its length.
_LEAD = re.compile(r"[\s>*_|]*(?:#{1,6}(?=\s)[\s*_]*)?")
_NUMBER = r"(?P<n>[0-9]{1,3}(?:\.[0-9]{1,3}){0,3})"
#: What ends a number, and what it is not the start of: "3.5", "1:1", "2-3 days". In a table it
#: is the edge of its cell.
_CLOSE = (r"(?:\s?[.):\]、](?:-(?=\s))?|\s?[-–—/](?=[\s*_]|$)|\s\|(?=\s))"
          r"[.:]?(?![0-9%,.])")  # fmt: skip
_REST = r"[ \t*_\N{IDEOGRAPHIC SPACE}]*(?:\|[ \t]*)?"
_POINT = "|".join(sorted(words.POINT_WORD, key=len, reverse=True))
_PART = "|".join(sorted((one for one in words.SECTION if one != "other"), key=len, reverse=True))
_SIGN = r"(?:(?:(?:no|nr|num|number|numéro|número)\b\.?|n[º°.]|[#№])\s*)?"

_BY_REVIEWER = re.compile(
    rf"(?:(?P<short>R(?P<r>[0-9]{{1,2}}))(?:\s?[.\-–_/:]\s?(?:[CQP]\s?)?|\s?[CQP]\s?)"
    rf"|(?P<long>(?:Reviewer|Referee|Rev\.?)\s*\#?\s*(?P<s>[0-9]{{1,2}}))"
    rf"(?:\s*[,:;.\-–—]?\s*(?:{_POINT})\s*{_SIGN}|\.))"
    rf"{_NUMBER}(?:{_CLOSE}|(?=[\s*_]|$)){_REST}",
    re.IGNORECASE,
)
_WORDED = re.compile(
    rf"(?P<word>(?:(?P<part>{_PART})\s+)?(?:{_POINT})|(?P<alone>{_PART})|(?P<one>[QCP]))"
    rf"\s*{_SIGN}{_NUMBER}(?P<close>{_CLOSE})?(?![0-9.,%]){_REST}",
    re.IGNORECASE,
)
_WORDED_CJK = re.compile(
    rf"(?P<word>{words.POINT_WORD_CJK})\s*#?\s*"
    rf"(?P<n>[0-9]{{1,3}}|[一二三四五六七八九十]{{1,3}}|[①-⑳])(?:\s*[.):、。]|(?=\s|$)){_REST}"
)
_SIGNED = re.compile(rf"\#\s?(?P<n>[0-9]{{1,3}})(?:{_CLOSE}|(?=[\s*_]|$)){_REST}")
_PLAIN = re.compile(
    rf"(?P<style>(?P<open>[(\[])?\s?{_NUMBER}"
    rf"(?(open)\s?[)\]][.:]?(?![0-9%,])|(?:{_CLOSE}|(?=[\s*_]|$)))){_REST}"
)
_LETTER = re.compile(
    rf"(?P<open>\()?(?P<n>[A-Za-z]|[ivx]{{2,5}}|[IVX]{{2,5}})(?P<close>[.):\]])"
    rf"(?=[\s*_]|$){_REST}"
)
_CJK = re.compile(
    rf"(?:(?P<sign>[①-⑳⑴-⒇])|(?P<open>\()?(?P<n>[一二三四五六七八九十]{{1,3}})"
    rf"(?P<close>[)、.,])){_REST}"
)
_BULLET = re.compile(r"[ \t>]*(?:[-–—*+•·▪◦‣●○■]|\N{BULLET})[ \t]+\S")

FIGURES, LETTERS, ROMAN = "figures", "letters", "roman"


@dataclass(frozen=True)
class Label:
    """A number at the start of a line. `style` is how it is written, the same for each of one
    list; `shown` is the number as an id writes it; the words after it start at `end`."""

    kind: str
    style: str
    value: tuple[int, ...]
    shown: str
    end: int
    #: The reviewer it names, "1" of "R1.3", and as it is written there.
    reviewer: str = ""
    named: str = ""
    referee: bool = False
    #: The part it names, "major" of "Major comment 3", and as it is written there.
    part: str = ""
    part_named: str = ""


def _lead(said: str) -> int:
    return _LEAD.match(said).end()  # type: ignore[union-attr]


def _value(said: str) -> tuple[int, ...] | None:
    parts = said.split(".")
    if len(parts) > 1 and any(len(one) > 1 and one[0] == "0" for one in parts):
        return None  # "1.05" is a quantity
    return tuple(int(one) for one in parts)


def _figures(style: str, said: str, end: int, **more: str | bool) -> tuple[Label, ...]:
    value = _value(said)
    if value is None or 0 in value:
        return ()
    shown = ".".join(str(one) for one in value)
    return (Label(FIGURES, style, value, shown, end, **more),)  # type: ignore[arg-type]


def by_reviewer(line: str) -> Label | None:
    """The number that names its reviewer too, "R1.3" or "Reviewer 1, comment 3:"."""
    said = folded(line)
    found = _BY_REVIEWER.match(said, _lead(said))
    if found is None:
        return None
    reviewer = str(int(found["r"] or found["s"]))
    named = line[found.start("short") : found.end("short")] if found["short"] else (
        line[found.start("long") : found.end("long")])  # fmt: skip
    referee = named.casefold().startswith("referee")
    labels = _figures("by reviewer", found["n"], found.end(), reviewer=reviewer,
                      named=named.strip(), referee=referee)  # fmt: skip
    return labels[0] if labels and reviewer != "0" else None


def labels_of(line: str) -> tuple[Label, ...]:
    """The readings of the number `line` starts with, none where it starts with none."""
    said = folded(line)
    at = _lead(said)
    if found := _BY_REVIEWER.match(said, at):
        label = by_reviewer(line)
        return (label,) if label else ()
    if found := _WORDED.match(said, at):
        rest = line[found.end() :].lstrip("\"'“‘«").strip()
        if found["close"] or (not found["one"] and not (rest and not rest[0].isalpha())
                              and not lower(rest)):  # fmt: skip
            word = " ".join(found["word"].casefold().split())
            part = (found["part"] or found["alone"] or "").casefold()
            return _figures(f"{word} 1", found["n"], found.end(),
                            part=words.SECTION.get(part, ""),
                            part_named=line[found.start("word") : found.end("word")]
                            if part else "")  # fmt: skip
        return ()
    if found := _SIGNED.match(said, at):
        return _figures("#1", found["n"], found.end())
    if found := _PLAIN.match(said, at):
        return _plain(found)
    if found := _LETTER.match(said, at):
        return _lettered(found)
    return () if said.isascii() else _in_cjk(said, at)


def _plain(found: re.Match[str]) -> tuple[Label, ...]:
    style = found["style"].replace(found["n"], "1", 1).replace(" ", "")
    if style == "1" and "." not in found["n"]:
        return ()  # "3 patients"
    return _figures(style, found["n"], found.end())


def _lettered(found: re.Match[str]) -> tuple[Label, ...]:
    said, end = found["n"], found.end()
    marks = f"{found['open'] or ''}{{}}{found['close']}"
    case = "a" if said.islower() else "A"
    readings = []
    number = words.roman(said)
    if number:
        readings.append(Label(ROMAN, marks.format("i" if case == "a" else "I"), (number,),
                              said, end))  # fmt: skip
    if len(said) == 1:
        at = ord(said.casefold()) - ord("a") + 1
        readings.append(Label(LETTERS, marks.format(case), (at,), said, end))
    return tuple(readings)


def _in_cjk(said: str, at: int) -> tuple[Label, ...]:
    found = _WORDED_CJK.match(said, at)
    if found:
        style, number = found["word"], words.cjk_number(found["n"])
    else:
        found = _CJK.match(said, at)
        if found is None:
            return ()
        number = words.cjk_number(found["sign"] or found["n"])
        style = "①" if found["sign"] else f"{found['open'] or ''}一{found['close']}"
    if not number:
        return ()
    return (Label(FIGURES, style, (number,), str(number), found.end()),)


def is_bullet(line: str) -> bool:
    return _BULLET.match(line) is not None


def indent(line: str) -> int:
    """How far in `line` starts, a tab as four spaces."""
    start = line[: len(line) - len(line.lstrip())][:100]
    return len(start.expandtabs(4))
