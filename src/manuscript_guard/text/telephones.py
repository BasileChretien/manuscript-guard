"""Where a text gives a telephone number.

A country writes its own in its own shape, so no list of shapes holds them all. What is read is
three things. How a number is built: groups of figures with one mark between two, an area code in
brackets, seven figures or more. Where it stands: after "+", in the three groups of North America
joined by hyphens or points, or after the word for a telephone. And what a result can be: an
interval, a decimal, a date, a run of years are never one.

Some shapes are a count's as well: "1 234 567", "1200-1500", "98765432". One of these is a telephone
number where the word for one stands as in an address, "Tel: 912 345 678", and not in a sentence,
"by telephone: 1 234 567 calls".
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from manuscript_guard.dates import readings

#: The figures of the shortest and of the longest, and of the shortest from "+" with no word.
_SHORTEST, _LONGEST, _ABROAD = 7, 15, 9
_SPACE = "[ \N{NO-BREAK SPACE}\N{NARROW NO-BREAK SPACE}]"
_DASH = "[-\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{EN DASH}]"
#: What stands between two groups.
_BETWEEN = (rf"(?:{_SPACE}{{1,2}}|[./]"
            rf"|{_SPACE}?{_DASH}{_SPACE}?)")
#: What cannot follow one: the rest of a word or of a number, or a per cent.
_ENDS = r"(?![\w%]|[.,]\d)"
_NUMBER = re.compile(rf"(?:\+?\(\+?\d{{1,5}}\){_BETWEEN}?|\+)?\d+"
                     rf"(?:{_BETWEEN}?\(\d{{1,5}}\){_BETWEEN}?\d+)?(?:{_BETWEEN}\d+)*{_ENDS}")
_FROM_ABROAD = re.compile(r"(?<![\w.,/%)-])(?=\(?\+[1-9])")
_NORTH_AMERICAN = re.compile(r"(?<![\w.,/+-])(?:1[ .-])?(?:\(\d{3}\) ?|\d{3}[-.])\d{3}[-.]\d{4}"
                             rf"{_ENDS}(?!-\d)")  # fmt: skip
_WORD = (r"(?:t[eé]l(?:[eé]phone|efax|efon[eo]?|éfono)?|(?:mobile |cell ?)?phone|(?:tele)?fax"
         r"|facsimile|mobile|mob|gsm|whatsapp|ph)")  # fmt: skip
#: What may stand between the word and the number, a line's end among it and no paragraph's.
_GAP = r"(?:[^\S\n]|[.:*_|]|\n(?![ \t]*\n))"
#: The word for one, or two of them, and what may stand before the number: "Tel./Fax:", "Phone
#: number:", "Tel (office):", "| Phone |", "by telephone at". A letter alone needs its colon.
_LABEL = re.compile(rf"(?<![\w-])(?:(?i:{_WORD}(?:\.?[ \t]*[/&][ \t]*{_WORD})?)\b"
                    r"(?P<told>\.?[ \t]+(?i:numbers?|no|nr)\b)?(?:[ \t]*\([A-Za-z ]{1,15}\))?"
                    rf"{_GAP}*(?:(?:is|on|at)\b{_GAP}*)?|[TPMF][ \t]*:[ \t*_]*)")  # fmt: skip
#: Before the word for one in an address: the start of a line, or of what a mark sets apart.
_APART = re.compile(r"(?:\A|[\n,;|·•/(])[ \t*_>|-]*\Z")
_EXTENSION = re.compile(r"[ \t]*[,;]?[ \t]*\(?(?i:extension|extn|ext|poste|x)[ \t.:]*\d{1,6}\b\)?")
_ANOTHER = re.compile(r"[ \t]*(?:[,;/&]|(?:or|and)\b)[ \t]*")
#: A number whose thousands are set apart, and a run of years.
_THOUSANDS = re.compile(rf"[1-9]\d{{0,2}}(?:(?:{_SPACE}\d{{3}})+|(?:\.\d{{3}})+)")
_YEARS = re.compile(r"(?:19|20)\d\d\D+(?:19|20)\d\d")


def telephones(text: str) -> Iterator[tuple[int, int]]:
    """Where each telephone number stands, with its extension. Two may overlap."""
    for found in _FROM_ABROAD.finditer(text):
        number = _NUMBER.match(text, found.start())
        if number and _figures(number[0]) >= _ABROAD and _is_one(number[0]):
            yield number.start(), _with_extension(text, number.end())
    for found in _NORTH_AMERICAN.finditer(text):
        yield found.start(), _with_extension(text, found.end())
    for label in _LABEL.finditer(text):
        told = label["told"] is not None or _in_an_address(text, label)
        at = label.end()
        while (number := _after_a_word(text, at, told)) is not None:
            end = _with_extension(text, number.end())
            yield number.start(), end
            another = _ANOTHER.match(text, end)
            if another is None:
                break
            at = another.end()


def _after_a_word(text: str, at: int, told: bool) -> re.Match[str] | None:
    """The telephone number that begins at `at`, in brackets of its own or none."""
    for start in (at, at + 1) if text[at : at + 1] == "(" else (at,):
        number = _NUMBER.match(text, start)
        if number and _is_one(number[0]) and (told or not _may_be_a_count(number[0])):
            return number
    return None


def _in_an_address(text: str, label: re.Match[str]) -> bool:
    """Whether the word for one is written as an address has it: with a capital, or set apart. A
    letter alone, "P:", has to be set apart."""
    before = text[max(0, label.start() - 40) : label.start()]
    return (label[0][0].isupper() and label[0][1:2].isalpha()
            or _APART.search(before) is not None)  # fmt: skip


def _figures(number: str) -> int:
    return sum(one.isdigit() for one in number)


def _is_one(number: str) -> bool:
    """Whether what is built as a telephone number can be one, and is no result and no date."""
    if not _SHORTEST <= _figures(number) <= _LONGEST or number.count("/") > 1:
        return False
    if "." in number:
        # Points join every group from the first of them on; a decimal has one, an interval two
        # with something else between.
        joined = re.sub(r"[\d()]+", "", number[number.index(".") :])
        if len(joined) < 2 or joined.strip("."):
            return False
    return not _YEARS.fullmatch(number) and not readings(number)


def _may_be_a_count(number: str) -> bool:
    """Whether a count, or two with a dash between, is written the same."""
    if number[0] in "+(0" or "(" in number:
        return False
    groups = re.findall(r"\d+", number)
    return (len(groups) == 2 or len(groups) == 1 and len(number) < _ABROAD
            or _THOUSANDS.fullmatch(number) is not None)  # fmt: skip


def _with_extension(text: str, end: int) -> int:
    found = _EXTENSION.match(text, end)
    return end if found is None else found.end()
