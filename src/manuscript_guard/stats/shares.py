"""A count and its share, n (%), as a paper's table prints them, against the denominator the
table names.

"640 (53.3)" under "Exposed (n = 1200)" says 640 of 1200, and 640 of 1200 is 53.33%. A
count copied from another row, a share from another column, or a denominator changed after
the table was made leaves the two apart. In a paper checked with `audit` nothing the
analysis computed binds them, so they are held to each other: the share the count gives of
its denominator against the share printed, within half a unit of its last printed place.

* **A cell is read as a count and its share** where it is a whole number and a number in
  brackets after it: "640 (53.3)", "640 (53.3%)", "640 [53.3]", or with its own
  denominator, "640/1200 (53.3)". The first column is the rows' labels, and never read so.
* **Only a column of shares is read.** A row whose label, or the label of the rows it falls
  under, names a mean, a median, an SD, an IQR or a range is never read, nor a column whose
  header names one: mean (SD) and median (IQR) never fire. Of the rest, a cell is read where
  something says it is a share: a "%" in the cell; "n (%)", "No. (%)" or "n/N (%)" in the
  row's label, in the label of the rows it falls under or in its column's header; or, for
  the categories of one characteristic, the rows under a label of their own (with its P
  value beside it or nothing), shares of its column that add up to about 100, all of them.
  A "%" alone in a label is a unit, and a row whose label ends on one, "Oxygen saturation,
  %", is a measure: a cell of it with no "%" and a number no more than 100 is never read
  (rounds 1 and 2 of #314: its mean (SD) was read as a count and its share, and then
  "Male sex (%) | 640 (58.0%)" went unread).
* **The denominator is the cell's own, or its column's**: the "n = N" of the column's header,
  the nearest above it in a row with no count in it. With neither, nothing is checked.
* **A share of the row, or of the categories' own total, is not wrong.** Where a row's
  shares add up to about 100 across its columns, it is read as shares of the row's total as
  well; and where a characteristic's categories add up to about 100 down a column, as shares
  of their own total, which is what a subtype of another row, or a share of those with data,
  is (round 1 of #314). The categories are then the longest run from the top that does: the
  row after them may be the next characteristic (round 2). That reading only lets a share
  off; it never says a cell is one (round 3: a mean's running sum passed through 100). A
  share is off only where no reading gives the share printed.
* **A row whose label carries a footnote marker is uncertain**: a note under the table may
  give it another denominator, those with data, say. It is listed, and says so.

A share off from its denominator says which denominators it fits: 54.2 is 640 of 1179 to
1182, which is what a share of those with data looks like.

A share a sentence writes with both its counts is read too (`written_shares`), for the
audit's Abstract: "164 of 250 (66%)", "164 out of 250 (66%)", "164/250 (65.6%)", with up
to three words between the counts and the bracket, "164 of 250 patients (66%)"; and
"66% (164/250)", "66% (164 of 250)", "66% (n = 164/250)". The bracket may go on after the
share, "(66%, 95% CI 60-72)". The "%" is needed: a number in brackets in a sentence is as
often anything else. A count with no denominator beside it, "n = 164 (66%)", gives no
share to check, and nor does a count over its denominator, "45% (2019/20)", a share over
100, a year and the next, "the 2019/2020 season (45%)", or a range written with a slash,
after a grade, a stage, a phase and the like, "Grade 3/4 neutropenia (12%)", or of two
numbers in a row up to 10, "3/4". The share is held to its
counts as a table's is: within half a unit of its last printed place, so a share exactly
half way, 1 of 8 printed "12%" or "13%", fits either way, and one cut short, 164 of 250
printed "65%", does not.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from manuscript_guard.findings import cut
from manuscript_guard.said import say
from manuscript_guard.text.tables import Table, TableCell

_SPACES = "\N{NO-BREAK SPACE}\N{THIN SPACE}\N{NARROW NO-BREAK SPACE} "
#: A whole number, with its thousands apart or not; not the start of "1,23". A comma after
#: it ends it: "Exposed, n = 40, n (%)" names 40 (round 1 of #314).
_COUNT = rf"(?:\d{{1,3}}(?:[,{_SPACES}]\d{{3}})+(?![\d.])|\d+(?![\d.]|,\d))"
_SHARE = re.compile(
    rf"(?P<count>{_COUNT})(?:\s*/\s*(?P<over>{_COUNT}))?\s*[(\[]\s*"
    r"(?P<percent>\d{1,3}(?:\.\d+)?)\s*(?P<sign>%)?\s*[)\]]"
)
#: What says the numbers under a label or a header are counts and their shares: "n (%)",
#: "No. (%)", "n/N (%)", "n, %". A "%" alone is a unit.
_SAYS_SHARES = re.compile(
    r"(?<![A-Za-z])(?:n|no\.?|number)\s*(?:/\s*n\s*)?(?:[(\[]\s*%\s*[)\]]|,\s*%)",
    re.IGNORECASE,
)
#: A label that ends on a unit in percent, "Oxygen saturation, %" or "LVEF (%)": a measure,
#: whose numbers are its mean and spread, unless "n" stands before the "%".
_UNIT = re.compile(r"(?:,|\()\s*%\s*\)?\s*$")
#: What else a characteristic's own label row may hold: nothing, its P value, or a dash
#: (round 2 of #314: a P beside the label made it a header, and its categories no run).
_P_ONLY = re.compile(
    r"(?i)\s*(?:p\s*)?(?:[<>=\N{LESS-THAN OR EQUAL TO}\N{GREATER-THAN OR EQUAL TO}]=?\s*)?"
    r"(?:\d*\.\d+(?:\s*[eE]-?\d+)?|[01]|[-\N{EN DASH}\N{EM DASH}])?"
    r"\s*[*\N{DAGGER}\N{DOUBLE DAGGER}]*\s*"
)
#: A denominator a header or a label names: "n = 1200", "(N=1,200)".
_N = re.compile(rf"(?<![A-Za-z])[nN]\s*=\s*(?P<n>{_COUNT})")
#: What says a number in brackets is not a share. Read before a "%": a label that names a
#: mean and an n (%) is read as neither.
_NOT_A_SHARE = re.compile(
    r"\b(?:mean|median|SD|SE|SEM|s\.d\.|standard\s+(?:deviation|error)|IQR|interquartile"
    r"|range|min(?:imum)?|max(?:imum)?|CI|percentiles?|quartiles?)\b",
    re.IGNORECASE,
)
#: Raised letters, and the superscript and subscript block.
_RAISED_LETTERS = f"{chr(0x1D2C)}-{chr(0x1D6A)}{chr(0x1D9B)}-{chr(0x1DBF)}"
_RAISED_DIGITS = f"{chr(0x2070)}-{chr(0x209F)}"
#: A footnote marker: a superscript, `^a^` as Markdown and the table reader write it, a
#: footnote's own `[^1]`, a dagger and its kin, a raised letter; an asterisk, a hash or a
#: raised digit at the end.
_NOTE = re.compile(
    r"\^[^^\s]{1,8}\^|\[\^[^\]\s]+\]|[\N{DAGGER}\N{DOUBLE DAGGER}\N{SECTION SIGN}"
    rf"\N{{PILCROW SIGN}}\N{{DOUBLE VERTICAL LINE}}{_RAISED_LETTERS}]"
    rf"|[*#\N{{SUPERSCRIPT ONE}}\N{{SUPERSCRIPT TWO}}\N{{SUPERSCRIPT THREE}}{_RAISED_DIGITS}]+\s*$"
)
#: Emphasis around a whole cell, `**12 (3.0)**`.
_EMPHASIS = re.compile(r"(\*{1,3}|_{1,3})(?P<inner>.+)\1")
#: How much of a row the context shows.
_CONTEXT = 160


@dataclass(frozen=True)
class Share:
    """A cell read as a count and its share."""

    line: int
    #: The cell as printed: "1,800 (50.0)".
    printed: str
    count: int
    #: As printed, without its sign: "53.3".
    percent: str
    #: The denominator the table names for it: the cell's own, or its column's header's.
    over: int | None
    #: Whether the cell names it, "640/1200 (53.3)".
    own: bool
    #: Where the row's shares add up to about 100 across it, their counts summed.
    row_total: int | None
    #: Where it is one of a characteristic's categories, and their shares in its column add
    #: up to about 100, their counts summed.
    run_total: int | None
    #: The row's label, as printed.
    label: str
    #: Why its denominator may be another, where the table says so.
    uncertain: str | None
    context: str
    #: The first column the cell stands in, counted as `_columns` counts them; None for a
    #: share a sentence writes.
    column: int | None = None


@dataclass(frozen=True)
class _Row:
    """A row with a cell shaped like a count and its share, and what the table said above
    it."""

    cells: tuple[tuple[int, TableCell, re.Match[str]], ...]
    label: str
    group: str
    over: dict[int, int]
    #: Each column whose header says it holds shares (True) or another statistic (False).
    said: dict[int, bool]
    #: Rows with no count between them share a run.
    run: int
    #: Whether the run opens under a label of its own: the categories of one characteristic.
    categories: bool
    context: str
    #: The table's row that heads this one's panel: the first, or the header repeated above.
    head: int = 0


def table_shares(table: Table) -> list[Share]:
    """Every cell of `table` read as a count and its share, in reading order."""
    found: list[Share] = []
    for row, read in _read(table):
        across = _row_total([match for _column, _cell, match, _total in read])
        for column, cell, match, down in read:
            own = match.group("over")
            found.append(Share(
                line=cell.line, printed=" ".join(cell.text.split()),
                count=_whole(match.group("count")),
                percent=match.group("percent"),
                over=_whole(own) if own else row.over.get(column), own=bool(own),
                row_total=across, run_total=down, label=row.label,
                uncertain=_uncertain(row, cell), context=row.context, column=column,
            ))  # fmt: skip
    return found


def _read(table: Table) -> Iterator[tuple[_Row, list]]:
    """Each row with a cell shaped like a count and its share, and the cells of it read as
    one: the column, the cell, its match and its categories' total."""
    rows = _rows(table)
    summed = _summed(rows)
    for row in rows:
        read = []
        for column, cell, match in row.cells:
            # Its categories' total, where it is one of a characteristic's categories, and
            # whether they all add up to 100, which says they are shares.
            total, members, whole = summed.get((row.run, column), (None, frozenset(), False))
            among = id(match) in members
            if _a_share(row, column, cell, match, among and whole):
                read.append((column, cell, match, total if among else None))
        yield row, read


def off(share: Share) -> bool:
    """Whether the share printed is not what the count gives of its denominator, nor of the
    row's total where its row reads as shares of that, nor of its categories' total."""
    if share.over is None:
        return False
    return not any(
        _fits(share.count, over, share.percent)
        for over in (share.over, share.row_total, share.run_total)
        if over is not None
    )


def described(share: Share) -> str:
    """What is wrong with a share that is `off`, and which denominators it would fit."""
    assert share.over is not None
    places = _places(share.percent)
    exact = Fraction(100 * share.count, share.over) if share.over else None
    gives = say("no share") if exact is None else f"{float(exact):.{places + 1}f}%"
    said = say("n (%) {share}: {count} of {over} is {gives}, not {percent}", share=share.printed,
               count=share.count, over=share.over, gives=gives, percent=share.percent)  # fmt: skip
    fits = _denominators(share.count, share.percent)
    if fits is not None:
        low, high = fits
        said = say("{said}; {percent}% is {count} of {low}" if high == low else
                   "{said}; {percent}% is {count} of {low} to {high}", said=said,
                   percent=share.percent, count=share.count, low=low, high=high)  # fmt: skip
    if share.uncertain:
        return say("{said} (uncertain: {why})", said=said, why=share.uncertain)
    return said


# ------------------------------------------------------------------------------ the rows


def _rows(table: Table) -> list[_Row]:
    rows: list[_Row] = []
    over: dict[int, int] = {}
    said: dict[int, bool] = {}
    group, run, categories = "", 0, False
    first, head = _named(table[0]) if table else {}, 0
    for index, row in enumerate(table):
        placed = list(_columns(row))
        label = row[0].text if row else ""
        shaped = tuple(
            (column, cell, match) for column, cell in placed[1:]
            if (match := _SHARE.fullmatch(_clean(cell.text)[0])) is not None
        )  # fmt: skip
        if not shaped:
            run, categories = run + 1, False
            others = [cell.text for _column, cell in placed[1:]]
            if label.strip() and all(_P_ONLY.fullmatch(text) for text in others):
                # A characteristic's own label, with its P value or nothing beside it.
                group, categories = label, True
            elif any(text.strip() for text in others):
                group = ""
                if index and repeats(row, first):
                    # A second panel: the n of the first is not this one's.
                    head = index
                    for column in first:
                        over.pop(column, None)
                for column, cell in placed[1:]:
                    _header(cell, column, over, said)
            continue
        context = " | ".join(" ".join(cell.text.split()) for cell in row)
        if len(context) > _CONTEXT:
            context = cut(context, _CONTEXT - 1) + "\N{HORIZONTAL ELLIPSIS}"
        rows.append(_Row(shaped, label, group, dict(over), dict(said), run, categories,
                         context, head))  # fmt: skip
    return rows


_AROUND = "()[],;: " + chr(9) + chr(10)


def _named(row: tuple[TableCell, ...]) -> dict[int, str]:
    """The name each column has in a header row, its n and its marks left out: "Cases
    (n = 100)" and "Cases" name one column. A header that names no column past the first
    names none."""
    names = {}
    for column, cell in _columns(row):
        name = " ".join(_N.sub(" ", _clean(cell.text)[0]).split()).strip(_AROUND)
        if name:
            names[column] = name.casefold()
    return names if any(names) else {}


def repeats(row: tuple[TableCell, ...], first: dict[int, str]) -> bool:
    """Whether a row further down is the table's header again, the head of a second panel:
    the names of the first header's columns, each in its column, with an n or without, under
    the first header's label or none (Basile, 2026-12-09). Its n is the one it prints, and
    where it prints none the panel has none: the categories under it were held to the first
    panel's n before."""
    if not first or not row:
        return False
    named = _named(row)
    return named == first or (not row[0].text.strip() and bool(named)
                              and named == {c: name for c, name in first.items() if c})


def _columns(row: tuple[TableCell, ...]) -> Iterator[tuple[int, TableCell]]:
    """Each cell with the first column it stands in, a cell spanning several counted as
    each of them."""
    column = 0
    for cell in row:
        yield column, cell
        column += max(cell.span, 1)


def _header(cell: TableCell, column: int, over: dict[int, int], said: dict[int, bool]) -> None:
    """What a header cell says of the columns under it: their denominator, where it names
    one, and whether they hold shares."""
    named = {_whole(match.group("n")) for match in _N.finditer(cell.text)}
    for each in range(column, column + max(cell.span, 1)):
        if len(named) == 1:
            over[each] = next(iter(named))
        if _NOT_A_SHARE.search(cell.text):
            said[each] = False
        elif _SAYS_SHARES.search(cell.text):
            said[each] = True


def _barred(row: _Row, column: int) -> bool:
    """Whether the row's label, the label over it or the column's header names another
    statistic."""
    return bool(_NOT_A_SHARE.search(row.label) or _NOT_A_SHARE.search(row.group)) or \
        row.said.get(column) is False  # fmt: skip


def _a_measure(row: _Row, cell: TableCell, match: re.Match[str]) -> bool:
    """Whether a cell is a measure's mean and spread: its row's label ends on a unit in
    percent, and the cell has no "%" and a number no more than 100. Under a header that says
    n (%), the mean (SD) of "Oxygen saturation, %" is printed beside the shares (round 1 of
    #314), and "Male sex (%) | 640 (58.0%)" is a share all the same (round 2)."""
    return bool(_UNIT.search(row.label)) and not _SAYS_SHARES.search(row.label) and \
        "%" not in cell.text and _whole(match.group("count")) <= 100  # fmt: skip


def _a_share(row: _Row, column: int, cell: TableCell, match: re.Match[str], among: bool) -> bool:
    if _barred(row, column) or _a_measure(row, cell, match):
        return False
    return "%" in cell.text or bool(_SAYS_SHARES.search(row.label)) or \
        bool(_SAYS_SHARES.search(row.group)) or row.said.get(column) is True or among  # fmt: skip


def _summed(rows: list[_Row]) -> dict[tuple[int, int], tuple[int, frozenset[int], bool]]:
    """Each run of a characteristic's categories, the rows under a label of their own, and
    each column in which their shares add up to about 100 from the top: their counts
    summed, which is what they are shares of, which cells they are (by `id` of their
    match), and whether they are the whole run. Only the whole run adding up to 100 says
    its cells are shares; a shorter one only lets them off (round 3 of #314)."""
    printed: dict[tuple[int, int], list[re.Match[str]]] = {}
    for row in rows:
        for column, cell, match in row.cells if row.categories else ():
            if not _barred(row, column) and not _a_measure(row, cell, match):
                printed.setdefault((row.run, column), []).append(match)
    found: dict[tuple[int, int], tuple[int, frozenset[int], bool]] = {}
    for where, matches in printed.items():
        kept = matches[: _categories(matches)]
        if kept:
            total = sum(_whole(match.group("count")) for match in kept)
            found[where] = (total, frozenset(id(match) for match in kept),
                            len(kept) == len(matches))  # fmt: skip
    return found


def _categories(matches: list[re.Match[str]]) -> int:
    """How many of a run's shares, from the top, are a characteristic's categories: the
    most of them, two or more, that add up to about 100, or none. A row after them is
    another characteristic, and does not join them (round 2 of #314: the subtypes of a row,
    followed by the next row, were held to the column's n again)."""
    total = slack = Fraction(0)
    taken = 0
    for at, match in enumerate(matches, start=1):
        percent = match.group("percent")
        total += Fraction(Decimal(percent))
        slack += _half(percent)
        if at >= 2 and abs(total - 100) <= slack:
            taken = at
    return taken


def _row_total(matches: list[re.Match[str]]) -> int | None:
    percents = [match.group("percent") for match in matches]
    if not _about_100(percents):
        return None
    return sum(_whole(match.group("count")) for match in matches)


def _about_100(percents: list[str]) -> bool:
    """Whether two or more printed shares add up to 100, within what their rounding allows."""
    if len(percents) < 2:
        return False
    total = sum(Fraction(Decimal(p)) for p in percents)
    return abs(total - 100) <= sum(_half(p) for p in percents)


#: Why the denominator a share is held to may not be its own.
_NOTED_ROW = say("the row's label carries a footnote marker, and a note may give it another "
                 "denominator")  # fmt: skip
_ROW_WITH_N = say("the row's label names an n of its own")
_NOTED_CELL = say("the cell carries a footnote marker, and a note may give it another "
                  "denominator")  # fmt: skip
_NOTED_GROUP = say("the label of the rows it falls under carries a footnote marker or an n of "
                   "its own")  # fmt: skip


def _uncertain(row: _Row, cell: TableCell) -> str | None:
    if _NOTE.search(row.label):
        return _NOTED_ROW
    if _N.search(row.label):
        return _ROW_WITH_N
    if _clean(cell.text)[1]:
        return _NOTED_CELL
    if _NOTE.search(row.group) or _N.search(row.group):
        return _NOTED_GROUP
    return None


# ----------------------------------------------------------------------- in a sentence

#: A count in a sentence: its thousands parted by a comma, a no-break space, a thin space or
#: a narrow no-break space, never by a plain space, which parts two numbers there, "In 2019
#: 164 of 250".
_SENTENCE_COUNT = (r"(?:\d{1,3}(?:[,\N{NO-BREAK SPACE}\N{THIN SPACE}\N{NARROW NO-BREAK SPACE}]"
                   r"\d{3})+(?![\d.])|\d+(?![\d.]|,\d))")  # fmt: skip
#: A count and its denominator: "164 of 250", "164 out of 250", "164/250".
_OF = r"(?:\s*/\s*|\s+(?:out\s+)?of\s+)"
_PERCENT = r"(?P<percent>\d{1,3}(?:\.\d+)?)\s*%"
#: What closes the bracket a share is in, or goes on in it: "(66%)", "(66%, 95% CI ...)".
_CLOSE = r"\s*(?P<close>[)\],;])"
#: The counts, then the share in brackets: "164 of 250 patients (66%)".
_COUNTS_FIRST = re.compile(
    rf"(?<![\w.,/])(?P<count>{_SENTENCE_COUNT}){_OF}(?P<over>{_SENTENCE_COUNT})"
    rf"(?:\s+[A-Za-z][A-Za-z'-]*){{0,3}}\s*(?P<open>[(\[])\s*{_PERCENT}{_CLOSE}"
)
#: The share, then its counts in brackets: "66% (164/250)", "66% (n = 164/250)".
_SHARE_FIRST = re.compile(
    rf"(?<![\w.,])(?P<percent>\d{{1,3}}(?:\.\d+)?)\s*%\s*(?P<open>[(\[])\s*(?:[nN]\s*=\s*)?"
    rf"(?P<count>{_SENTENCE_COUNT}){_OF}(?P<over>{_SENTENCE_COUNT}){_CLOSE}"
)


def _a_year_pair(count: int, over: int) -> bool:
    """Whether a count and its denominator are a year and the next, "2019/2020" or
    "2019/20": a season, an academic year, a financial year."""
    return 1900 <= count <= 2099 and over in (count + 1, (count + 1) % 100)


def _no_share(count: int, over: int, percent: str) -> bool:
    """Whether what reads as a count, its denominator and its share is none: a count over
    its denominator, "45% (2019/20)", a share over 100, or a year and the next, "the
    2019/2020 season (45%)" (round 1 of #664: each was said off its counts, and its
    percentage no longer looked for)."""
    return count > over or Decimal(percent) > 100 or _a_year_pair(count, over)


#: The words a range of grades, stages, phases and the like follows: "grade 3/4", "phase
#: 1/2" (round 1 of #668).
_RANGE_NAMED = re.compile(
    r"(?i)\b(?:grades?|stages?|phases?|types?|class(?:es)?|levels?|steps?|lines?|cycles?)"
    r"\s*\Z"
)
_SLASH = re.compile(r"\s*/\s*")


def _named_range(text: str, match: re.Match[str]) -> bool:
    """Whether a count and its denominator are written with a slash after a word a range
    follows, its second number no more than 10, as a grade's, a stage's or a phase's is:
    "Grade 3/4 neutropenia (12%)", not "troponin levels 12/40 (30%)"."""
    return bool(_SLASH.fullmatch(text, match.end("count"), match.start("over"))) and \
        _whole(match["over"]) <= 10 and \
        bool(_RANGE_NAMED.search(text, max(0, match.start("count") - 12),
                                 match.start("count")))  # fmt: skip


def _consecutive(text: str, match: re.Match[str]) -> bool:
    """Whether a count and its denominator are written with a slash and are two numbers in
    a row, the second no more than 10: "3/4 neutropenia (12%)", a range whatever word is
    before it. A share of three in four written so, "3/4 (75%)", is lost with it."""
    count, over = _whole(match["count"]), _whole(match["over"])
    return bool(_SLASH.fullmatch(text, match.end("count"), match.start("over"))) and \
        over == count + 1 <= 10  # fmt: skip


def _a_range(text: str, match: re.Match[str]) -> bool:
    """Whether what reads as a count and its denominator is a range written with a slash
    (round 1 of #668: "Grade 3/4 neutropenia (12%)" was said to be 3 of 4, not 12). Counts
    in brackets after their share, "75% (3/4)", are never a range (round 2)."""
    return _named_range(text, match) or (match.re is _COUNTS_FIRST and _consecutive(text, match))


def written_shares(text: str) -> list[tuple[Share, int]]:
    """Each share `text` writes in a sentence with both its counts, in reading order, and
    the offset its percentage starts at; the line is the percentage's. A count over its
    denominator, a share over 100 and a year with the next are no share (`_no_share`), nor
    is a range written with a slash (`_a_range`)."""
    found = []
    for pattern in (_COUNTS_FIRST, _SHARE_FIRST):
        for match in pattern.finditer(text):
            count, over = _whole(match["count"]), _whole(match["over"])
            if _no_share(count, over, match["percent"]) or _a_range(text, match):
                continue
            printed = " ".join(text[match.start() : match.start("close")].split())
            printed += match["close"] if match["close"] in ")]" else \
                {"(": ")", "[": "]"}[match["open"]]  # fmt: skip
            at = match.start("percent")
            found.append((Share(
                line=text.count("\n", 0, at) + 1, printed=printed, count=count,
                percent=match["percent"], over=over, own=True, row_total=None,
                run_total=None, label="", uncertain=None, context=printed,
            ), at))  # fmt: skip
    return sorted(found, key=lambda one: one[1])


# --------------------------------------------------------------------------- arithmetic


def _whole(printed: str) -> int:
    return int(re.sub(rf"[,{_SPACES}]", "", printed))


def _places(percent: str) -> int:
    return len(percent.partition(".")[2])


def _half(percent: str) -> Fraction:
    """Half a unit in the last printed place: "53.3" stands for 53.25 to 53.35."""
    return Fraction(1, 2 * 10 ** _places(percent))


def _fits(count: int, over: int, percent: str) -> bool:
    if over <= 0:
        return False
    return abs(Fraction(100 * count, over) - Fraction(Decimal(percent))) <= _half(percent)


def _denominators(count: int, percent: str) -> tuple[int, int] | None:
    """The denominators of which `count` is the printed share, lowest and highest, or None
    where there are none or no end to them."""
    printed, half = Fraction(Decimal(percent)), _half(percent)
    if count <= 0 or printed - half <= 0:
        return None
    low = math.ceil(Fraction(100 * count) / (printed + half))
    high = math.floor(Fraction(100 * count) / (printed - half))
    return (low, high) if low <= high else None


def _clean(text: str) -> tuple[str, bool]:
    """A cell's text without the emphasis around it or a footnote marker after it, and
    whether it had a marker."""
    text = " ".join(text.split())
    emphasis = _EMPHASIS.fullmatch(text)
    text = emphasis.group("inner").strip() if emphasis else text
    noted = False
    while text and (marker := _NOTE.search(text)) is not None and marker.end() == len(text):
        text, noted = text[: marker.start()].rstrip(), True
    return text, noted
