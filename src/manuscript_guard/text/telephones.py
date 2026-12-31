"""Where a text gives a telephone number.

There is no end to the ways one is written: each country has its groups, its marks between them and
its words before them. There are few ways to write a result. So a telephone number is read as what
is no result: groups of figures, seven to fifteen in all, joined by a space, a point, a hyphen, a
slash or an area code in brackets, that are no decimal, no interval of two, no date and no years.

What more is asked depends on what stands before it:

* "+", or a 0 with a figure after it, begins no count. Nine figures are enough, with no word, and
  eleven after "+1" or "+7", as every number there has.
* The three groups of North America, 555-123-4567, need no word either.
* After the word for a telephone, seven figures are enough.

A count may be written as a telephone number is: "1 234 567", "1200-1500", "98765432". One of these
is a telephone number after the word as an address has it, "Tel: 912 345 678", or "reached by
telephone at", and with nothing counted after it, as in "Telephone: 1 234 567 calls".
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from manuscript_guard.dates import readings

#: The figures of the shortest and of the longest, and of the shortest with no word before it.
_SHORTEST, _LONGEST, _WORDLESS = 7, 15, 9
#: Ten figures follow the 1 of North America and the 7 of Russia, so "+123 456 789" is a change.
_AFTER_ONE_OR_SEVEN = 11
_SPACE = "[ \N{NO-BREAK SPACE}\N{NARROW NO-BREAK SPACE}]"
_DASH = "[-\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{EN DASH}]"
#: What joins two counts, "1200-1500", and of these, what may part two telephone numbers.
_JOINS = rf"{_SPACE}?(?:/|{_DASH}){_SPACE}?"
_PARTS = re.compile(rf"{_SPACE}?/{_SPACE}?|{_SPACE}{_DASH}{_SPACE}")
#: Figures that are no part of a word, "4B", nor a per cent. An extension may touch them, "4567x89".
_FIGURES = r"\d+(?=x\d|[\W_]|\Z)(?!%)"
#: An area code in brackets, "(06-1)" in Budapest.
_CODE = rf"\(\+?{_SPACE}?\d{{1,5}}(?:[ -]\d)?\)"
_FIRST = re.compile(rf"(?:\+{_SPACE}?)?(?:{_CODE}|{_FIGURES})")
#: The next group. Only beside a bracket may nothing stand between two.
_NEXT = re.compile(rf"(?P<mark>{_JOINS}|{_SPACE}{{1,2}}|\.)?(?:{_CODE}|{_FIGURES})")
#: What stands before one with no word: no part of a word or of a longer number.
_ALONE = r"(?<![^\W_])(?<![.,/%)+\N{EN DASH}-])"
#: The rest of a number, which what is read cannot be a part of.
_GOES_ON = re.compile(r"\.\d")
#: "+", or a 0 that is not within a count, "9 061 009".
_BEGINS_NO_COUNT = re.compile(rf"{_ALONE}(?=\(?\+[1-9]|(?<!\d{_SPACE})\(?0\d)")
_ONE_OR_SEVEN = re.compile(rf"\(?\+{_SPACE}?[17]")
#: No area code begins with 0 or 1.
_NORTH_AMERICAN = re.compile(rf"{_ALONE}(?:1[ .-])?(?:\([2-9]\d\d\) ?|[2-9]\d\d[-.])"
                             r"\d{3}[-.]\d{4}(?=x\d|[\W_]|\Z)(?!%|[.,]\d|-\d)")  # fmt: skip

_WORD = (r"(?:t[eé]l(?:[eé]ph?[oó]n[aeiou]?|efoon|efax|em[oó]vel)?|tlf|(?:tele)?fax|facsimile"
         r"|(?:tele|cell ?|mobile )?phone|ph|mobile|mob|m[oó]vil|cell|cellular|celular|handy"
         r"|gsm|whatsapp|(?:direct|land) ?line)")  # fmt: skip
#: What may stand between the word and the number, a line's end among it and no paragraph's.
_GAP = r"(?:[^\S\n]|[.:*_|\[\N{EN DASH}-]|\n(?![ \t]*\n))"
#: The word for one, or two of them, and what may stand before the number: "Tel./Fax:", "Phone
#: number:", "Tel (office):", "| Phone |", "by telephone at". A letter alone needs its colon.
_LABEL = re.compile(
    rf"(?<![^\W_])(?<!-)(?:(?i:{_WORD}(?:\.?[ \t]*(?:[/&+]|and\b|or\b)[ \t]*{_WORD})?)(?![^\W_])"
    r"(?P<told>\.?[ \t]+(?i:numbers?|no|nr)\b)?(?:[ \t]*\([A-Za-z ]{1,15}\))?"
    rf"{_GAP}*(?P<at>(?:(?P<is>is)|on|at)\b{_GAP}*)?"
    r"|(?P<letter>[TPMF])[ \t]*:[ \t*_]*)")  # fmt: skip
#: Before the word in an address: the start of a line, or of what a mark sets apart, and at most
#: whose telephone it is.
_APART = re.compile(r"(?:(?P<line>\A|[\n|·•])[ \t*_>|-]*|[,;/(][ \t*_]*|\d\)?[ \t]+)"
                    r"(?:(?i:office|work|home|direct|main|private|personal|business|contact"
                    r"|department|lab|laboratory|clinic|hospital|secretary|my|our)[ \t]+)?\Z")
#: Before the word where "is" leads to the number: "my direct line is", "my secretary's mobile is".
_MINE = re.compile(r"\b(?i:my|our|his|her)\s(?:\w+(?:['\N{RIGHT SINGLE QUOTATION MARK}]s?)?\s)?\Z")
#: Or somebody's, where what is said begins with whose: "The corresponding author's mobile is".
_SOMEBODYS = re.compile(
    r"(?:\A|\n[ \t]*\n|[.,;:(]\s|\bthat\s)\s{0,3}(?:(?i:the)\s)?"
    r"(?:(?i:corresponding|first|last|senior)\s)?"
    r"(?:(?i:author|secretary|assistant|colleague|coordinator)"
    r"|(?:Dr|Prof|Professor|Mrs?|Ms)\.?(?:\s[\w-]+){1,2})"
    r"['\N{RIGHT SINGLE QUOTATION MARK}]s?\s(?:\w+\s)?\Z")
#: But a sentence that says how many there were has a count after "is", whatever stands before it:
#: "the number of patients reached by WhatsApp is". It goes no further than the next thing said.
_HOW_MANY = re.compile(
    r"\b(?i:numbers?|sum|totals?|counts?|mean|median|average)\sof\s(?:[a-z-]+\s)??"
    r"(?!(?:his|this|its|us)\b)(?:[a-z-]*[a-rt-z]s|those|people|women|men|children)\s"
    r"(?:(?!\b(?:is|are|was|were|has|have|had|will|can|and|but|so|as|since|because|while)\b)"
    r"(?:(?:Dr|Prof|Mrs?|Ms)\.|[^\d.,;:?!|]))*\Z")
#: Before the word in a sentence, whose line may be broken there.
_IN_A_SENTENCE = re.compile(r"\b(?i:by|via|through|over|per|the|an?|or|and|with|of|to|from|in)\s\Z")
#: A word that is an address's in a bracket or after a comma too, where "telephone" may be how some
#: were reached.
_SHORT = re.compile(r"(?i:tel|fax|ph|mob|tlf)(?![^\W_])")
#: A word, a unit or a share on the same line says what was counted, unless the word goes on with
#: the sentence or the address.
_ON = (r"(?:or|and|if|for|when|between|from|during|until|any|my|our|please|e-?mail|web|https?|www"
       rf"|extn?|extension|poste|office|home|work|{_WORD})\b|x ?\d|to\b(?! ?\d)|[\w.+-]{{1,64}}@"
       r"|[\w.-]{1,64}\.(?:org|com|net|edu|gov|eu)\b")
_COUNTED = re.compile(rf"[*_]{{0,2}}{_SPACE}{{0,2}}(?:\([\d.,]{{1,6}}{_SPACE}?%|/?(?!{_ON})"
                      r"(?:[a-zµß-öø-ÿ]|[kMGT]?(?:Hz|Bq|Gy|Pa|eV|IU)\b|%))")  # fmt: skip
#: In a sentence the line may be broken before what was counted, and these go on with it.
_IN_THE_SENTENCE = re.compile(
    rf"[*_]{{0,2}}(?:{_SPACE}{{0,2}}\n)?(?P<on>{_SPACE}{{0,2}}(?:in|on|at|by|with|before|after|as"
    r"|should|but|because|since|unless|whenever|where|which|outside|within|directly)\b)?")
_EXTENSION = re.compile(r"[ \t]{0,3}[,;]?[ \t]{0,3}\(?(?i:extension|extn|ext|poste|x|#)[ \t.:]{0,3}"
                        r"\d{1,6}\b\)?")  # fmt: skip
#: Between a number and another of the same word, with a remark on the first, "(office)".
_ANOTHER = re.compile(rf"(?:[ \t]?\([A-Za-z ]{{1,15}}\))?(?:{_JOINS}|[ \t]{{0,3}}(?:[,;&]"
                      r"|(?:or|and)\b)[ \t]{0,3})")  # fmt: skip

# ---------------------------------------------------------------- how a result is written
_THOUSANDS = rf"[1-9]\d{{0,2}}(?:(?:{_SPACE}\d{{3}})+|(?:\.\d{{3}})+)"
#: A series may begin with 0, "0-6-12-24 months", and none of so many may have answered, "0/1204".
_NOUGHT = rf"0(?={_SPACE}?/|(?:{_JOINS}\d\d?)+(?!(?:{_JOINS})?\d))"
_COUNT = rf"(?:{_THOUSANDS}|[1-9]\d{{0,7}}|{_NOUGHT})(?:\.\d{{1,4}})?"
_ONE_COUNT = re.compile(_COUNT)
_COUNTS = re.compile(rf"{_COUNT}(?:{_JOINS}{_COUNT})*")
#: The rest of a range or of a short series, where what is counted follows the whole of it.
_TO_ANOTHER = re.compile(rf"(?:{_JOINS}{_COUNT}){{0,4}}")
_RANGE = re.compile(rf"\+{_SPACE}?({_COUNT}){_SPACE}?{_DASH}{_SPACE}?({_COUNT})")
#: More than four decimals are a result's after 0 alone: "39 06.12345678" is Rome.
_DECIMAL = re.compile(r"0\.\d+|[1-9]\d*\.\d{1,4}")
#: And after one figure from "+", no country's number but 1 or 7: "+1.6177262000" is Boston.
_CHANGE = re.compile(r"\+[2-689]\.\d+")
#: So many of so many. "617/726-2000" has more figures.
_OF_SO_MANY = re.compile(rf"{_COUNT}{_SPACE}?/{_SPACE}?{_COUNT}")
_YEARS = re.compile(r"(?:19|20)\d\d(?:\D+(?:19|20)\d\d)+")
#: A day in figures, or a month, wherever it stands in what is read. "82-2-2072" is Seoul.
_DAY, _YEAR = r"(?:0?[1-9]|[12]\d|3[01])", r"(?:19\d|20[0-3])\d"
_DATE = re.compile(rf"(?<!\d)(?:{_DAY}([/.-]){_DAY}\1{_YEAR}|{_YEAR}([/.-]){_DAY}\2{_DAY}"
                   rf"|{_DAY}/{_DAY}/\d\d(?!/)|{_DAY}/{_YEAR}"
                   rf"|{_DAY}\.{_YEAR}{_JOINS}{_DAY}\.{_YEAR})(?!\d)")  # fmt: skip
#: A row of figures as telephone numbers are made of, whether or not it is one.
_ROW = re.compile(rf"(?:\d|{_SPACE}|{_DASH}|[().+/])*")


def telephones(text: str) -> Iterator[tuple[int, int]]:
    """Where each telephone number stands, with its extension. Two may overlap."""
    for found in _BEGINS_NO_COUNT.finditer(text):
        end = _built(text, found.start())
        if end is None:
            continue
        number = text[found.start() : end]
        counted = (not _has_its_country(number) and (_may_be_a_count(number) or _goes_up(number))
                   and _is_counted(text, end, in_a_sentence=True))  # fmt: skip
        fewest = _AFTER_ONE_OR_SEVEN if _ONE_OR_SEVEN.match(number) else _WORDLESS
        if _figures(number) >= fewest and _is_one(number) and not counted:
            yield found.start(), _with_extension(text, end)
    for found in _NORTH_AMERICAN.finditer(text):
        yield found.start(), _with_extension(text, found.end())
    for label in _LABEL.finditer(text):
        at = label.end()
        while (span := _after_a_word(text, at, label)) is not None:
            yield span
            another = _ANOTHER.match(text, span[1])
            if another is None:
                break
            at = another.end()


def follows_a_word(text: str, at: int) -> bool:
    """Whether the figures at `at` are of a row that the word for a telephone stands right before,
    long enough for the number of one or nearly, "Tel: 13 12 13"."""
    for label in _LABEL.finditer(text, max(0, at - 60), at + 40):
        row = _ROW.match(text, label.end())
        if row is None or label["letter"] or not label.end() <= at < row.end():
            continue
        if _figures(row[0]) >= _SHORTEST - 1 and not text.startswith("%", row.end()):
            return True
    return False


def _after_a_word(text: str, at: int, label: re.Match[str]) -> tuple[int, int] | None:
    """Where the telephone number that begins at `at` stands, in brackets of its own or none."""
    for start in (at, at + 1) if text[at : at + 1] == "(" else (at,):
        end = _built(text, start)
        if end is None or not _is_one(number := text[start:end]):
            continue
        if not _may_be_a_count(number) or (
            _in_an_address(text, label, number)
            and not _is_counted(text, end, in_a_sentence=label["at"] is not None)
        ):  # fmt: skip
            return start, _with_extension(text, end)
    return None


def _built(text: str, at: int, *, first: bool = True) -> int | None:
    """Where the groups of figures that begin at `at` end, or None where they are too few or too
    many. A slash, or a dash between spaces, may begin another number after a whole one,
    which is looked for from the `first` alone, so that a row of them is not read from each."""
    group = _FIRST.match(text, at)
    if group is None:
        return None
    end, figures = group.end(), _figures(group[0])
    whole = None if group[0].endswith(")") else end
    while (group := _NEXT.match(text, end)) is not None:
        mark = group["mark"]
        if mark is None and text[end - 1] != ")" and text[end] != "(":
            break
        if mark and _PARTS.fullmatch(mark) and figures >= _SHORTEST:
            # A number of its own, or what is counted: "... 70 - 312 patients".
            if (not first or _built(text, group.end("mark"), first=False) is not None
                    or _COUNTED.match(text, group.end())):  # fmt: skip
                break
            # Too much for one: "... 70 - 12 500 patients", or the end of another, "/ 270001".
            rest = _ONE_COUNT.match(text, group.end("mark")) or group
            if whole == end and figures + _figures(rest[0]) > _LONGEST:
                if _COUNTED.match(text, rest.end()):
                    break
                return None if _NEXT.match(text, group.end()) else group.end()
        end, figures = group.end(), figures + _figures(group[0])
        if figures > _LONGEST:
            return None
        if text[end - 1] != ")":
            whole = end
    if whole is None or _GOES_ON.match(text, whole) or _figures(text[at:whole]) < _SHORTEST:
        return None
    return whole


def _in_an_address(text: str, label: re.Match[str], number: str) -> bool:
    """Whether the word for one is written as an address has it, with a capital or at the start of
    its line, or leads to the number, "by telephone at". In a bracket or after a comma it may say
    how some were reached, and a letter alone is as often a sex or a P value. The number is then
    longer than a count of anything, and no range."""
    before = text[max(0, label.start() - 40) : label.start()]
    leads = label["told"] or label[0][0].isupper() or label["at"]
    if label["is"]:
        sentence = max(0, label.start() - 160), label.start()
        leads = (_SOMEBODYS.search(text, *sentence)
                 or (label["told"] or label[0][0].isupper() or _MINE.search(before))
                 and not _HOW_MANY.search(text, *sentence))  # fmt: skip
    if leads and not label["letter"]:
        return True
    apart = _APART.search(before)
    if apart is None or _IN_A_SENTENCE.search(before):
        return False
    begins = apart["line"] is not None
    if begins and label["letter"] is None or _SHORT.match(label[0]):
        return True
    return ((begins or label["letter"] is None) and _figures(number) >= _WORDLESS
            and re.search(rf"/|{_DASH}", number) is None)  # fmt: skip


def _figures(number: str) -> int:
    return sum(one.isdigit() for one in number)


def _is_one(number: str) -> bool:
    """Whether what is built as a telephone number is no decimal, no rate, no date and no years."""
    parts = re.findall(r"[\d.]+", number)
    decimals = sum(_DECIMAL.fullmatch(one) is not None for one in parts)
    # "+33.2 31 06 46 70" has a decimal's shape in it, and "12.5/100000" is a rate.
    if decimals > 1 or decimals and (len(parts) == 1 or len(parts) == 2
                                     and re.search(rf"/|{_DASH}", number)):  # fmt: skip
        return False
    if _OF_SO_MANY.fullmatch(number) and _figures(number) < _WORDLESS:
        return False
    return not (_YEARS.fullmatch(number) or _DATE.search(number) or _CHANGE.fullmatch(number)
                or readings(number))  # fmt: skip


def _may_be_a_count(number: str) -> bool:
    """Whether a count, or several with a hyphen or a slash between, is written the same."""
    return _COUNTS.fullmatch(number.removeprefix("+")) is not None


def _has_its_country(number: str) -> bool:
    """Whether it is from "+" and too long for a change a paper reports. The finding says to write
    a telephone number so, and it has to pass then, whatever word follows. A range that goes up
    between two ends of five figures, "+20 000-35 000", may be a change all the same."""
    ends = _RANGE.fullmatch(number)
    if ends is not None:
        low, high = ("".join(re.findall(r"\d", end)) for end in ends.groups())
        if len(low) == len(high) == 5 and low < high:
            return False
    return "+" in number and _figures(number) > _WORDLESS


def _goes_up(number: str) -> bool:
    """Whether its groups are of two figures and each is more than the last, as doses are listed."""
    groups = re.findall(r"\d+", number)
    return {len(one) for one in groups} == {2} and groups == sorted(set(groups))


def _is_counted(text: str, end: int, *, in_a_sentence: bool) -> bool:
    """Whether what was counted follows the number, or the range the number begins."""
    rest = _TO_ANOTHER.match(text, end)
    at = end if rest is None else rest.end()
    if in_a_sentence and (then := _IN_THE_SENTENCE.match(text, at)) is not None:
        if then["on"]:
            return False
        at = then.end()
    return _COUNTED.match(text, at) is not None


def _with_extension(text: str, end: int) -> int:
    found = _EXTENSION.match(text, end)
    return end if found is None else found.end()
