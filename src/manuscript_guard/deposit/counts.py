"""The counts a deposited fragment would publish that the data custodian forbids.

G2 reads the counts the manuscript prints. A deposit publishes more: the whole fragment,
each value beside its display, every table cell, and the cards of the models and variables,
which count the events at each level and the rows a variable is missing from. "<5" in the
paper holds nothing back when the file beside it says 3. So where `paper.yaml` declares the
custodian's minimum, each fragment is read for a count from one to below it:

- a value that is a count as G2 reads one (`is_count`: a whole number with no unit that is
  neither a parameter, a software version nor a label), whatever its display says;
- a table cell that is a whole number alone, over its denominator, with its share in
  brackets, or both: "3", "3/412", "3 of the 412", "3 (0.7%)", "3/412 (0.7%)", the share
  with a middle dot or a decimal comma or behind a bound, "3 (<1%)", or as an interval, "3
  (0.7% to 1.2%)", thousands grouped by a comma or a space (`count_in_cell`). In the first
  column, which names the rows, only a count with its share or its denominator: a row named
  "2" is a category. A number past a hundred in the brackets is a denominator or a rate, "3
  (412)" (round 1 of #1075). A decimal comma is two numbers where another cell writes a
  decimal point inside a count's or an estimate's brackets, "4 (2,7)" beside "12 (3.5%)" a
  median and its quartiles (Basile, 2026-12-14; the fix-only round of #1075);
- in a model card, the rows it read, used and dropped, its events and its trials, and its
  events at each level of each variable;
- in a variable card, the rows it is missing from.

A cell that reads as a count and is none, a reference ratio of 1 typed bare, is said like the
rest, and the data custodian signs the list off where it is acceptable to them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.contracts.values import RESULTS, Value
from manuscript_guard.findings import FAIL, Finding
from manuscript_guard.gates.custodian import is_count, minimum_cell_count
from manuscript_guard.said import say
from manuscript_guard.sign_offs import Signable, digest_of, settle

GATE = "PACKAGE"
SMALL_COUNTS = f"{GATE}/custodian/small-counts"
ROLE = "data_custodian"

#: A share's number: with a point, a middle dot or a decimal comma, or with nothing before
#: its point (".7", round 2 of #388).
_NUMBER = r"(?:\d+(?:[.,\N{MIDDLE DOT}]\d+)?|[.\N{MIDDLE DOT}]\d+)"
#: A share as a cell writes it in brackets: the number, with a percent sign or none, behind a
#: bound or not. A P behind a bound, "1 (<0.001)", is read as a share too: in a column of
#: n (%), "2 (<0.1)" is a count, and a small count let through is worse than one signed off
#: (the fix round of #388; Basile kept it so on 2026-12-14).
_BOUND = r"[<>\N{LESS-THAN OR EQUAL TO}\N{GREATER-THAN OR EQUAL TO}]"
_SHARE = rf"{_BOUND}?\s*{_NUMBER}\s*%?"
#: A share as an interval, its second bound with its percent sign: "0.7% to 1.2%", "0.7-1.2%"
#: (F07 of the Known-gaps triage). With no percent sign it is an estimate's interval.
_SPAN = rf"{_NUMBER}\s*%?\s*(?:to|-|\N{{EN DASH}})\s*{_NUMBER}\s*%"
#: A whole number, its thousands grouped or not: "1,234", "1 234", with a no-break, a thin or
#: a narrow no-break space (F07 of the Known-gaps triage).
_SEPARATOR = r"[, \N{NO-BREAK SPACE}\N{THIN SPACE}\N{NARROW NO-BREAK SPACE}]"
_WHOLE = rf"\d{{1,3}}(?:{_SEPARATOR}\d{{3}})+(?!\d)|\d+"
#: The superscript letters "ᵃ" to "ᶻ", which Unicode has for every letter but q.
_SUPERSCRIPT_LETTERS = "".join(map(chr, (
    0x1D43, 0x1D47, 0x1D9C, 0x1D48, 0x1D49, 0x1DA0, 0x1D4D, 0x02B0, 0x2071, 0x02B2, 0x1D4F,
    0x02E1, 0x1D50, 0x207F, 0x1D52, 0x1D56, 0x02B3, 0x02E2, 0x1D57, 0x1D58, 0x1D5B, 0x02B7,
    0x02E3, 0x02B8, 0x1DBB)))  # fmt: skip
#: A footnote mark: "*", "†", "‡", "§", "¶", "‖", "#", a superscript letter, or a superscript
#: digit (round 2 and the fix round of #388; F07 of the Known-gaps triage). A superscript
#: digit after 10 is read as a mark too, "10³" the count 10, which the custodian signs off
#: where it is a power (Basile, 2026-12-14).
_SIGNS = (r"*#\N{DAGGER}\N{DOUBLE DAGGER}\N{SECTION SIGN}\N{PILCROW SIGN}"
          r"\N{DOUBLE VERTICAL LINE}")
_MARK = (
    rf"[{_SIGNS}{_SUPERSCRIPT_LETTERS}\N{{SUPERSCRIPT ZERO}}\N{{SUPERSCRIPT ONE}}"
    r"\N{SUPERSCRIPT TWO}\N{SUPERSCRIPT THREE}\N{SUPERSCRIPT FOUR}-\N{SUPERSCRIPT NINE}]"
)
#: Footnote marks, one or several, with commas between or none, or Markdown's "^a,b^".
_IN_CARETS = rf"[A-Za-z0-9{_SIGNS}]"
_MARKS = rf"(?:{_MARK}+(?:,{_MARK}+)*|\^{_IN_CARETS}+(?:,{_IN_CARETS}+)*\^)?"
#: A cell that states one count: the count alone, over its denominator ("3/412", "3 of
#: 412", F14 of the Known-gaps triage, "3 of the 412"), with its share in round or square
#: brackets, or both ("3/412 (0.7%)", round 1 of #388), with footnote marks after the count
#: or after the share. The count is a whole number with no sign and no point.
_COUNT_CELL = re.compile(
    rf"\s*(?P<count>{_WHOLE})\s*{_MARKS}\s*"
    rf"(?P<over>(?:/|\bof\b(?:\s+the\b)?)\s*(?:{_WHOLE})\s*)?"
    rf"(?:[(\[]\s*(?P<share>{_SPAN}|{_SHARE})\s*[)\]])?\s*{_MARKS}\s*"
)
#: A number in brackets whose comma groups thousands, a denominator, "4 (1,234)": no list,
#: whatever the table writes (round 1 of #1075).
_GROUPED_COMMA = re.compile(r"[1-9]\d{0,2}(?:,\d{3})+")
#: A cell that is a count or an estimate with numbers in brackets after it, "12 (3.5%)", "12/412
#: (2.9%)", "1.2 (0.9-1.6)", "-0.4 (-0.9 to 0.1)": where those brackets hold a point, the
#: table writes a decimal point (the fix-only round of #1075). Each number inside is written
#: with a point or none, and the numbers are told apart by a separator alone, so that a cell
#: that is none is refused without trying every way of splitting it.
_SIGN = r"[-\N{MINUS SIGN}]?"
_INSIDE_NUMBER = rf"(?:{_BOUND}\s*)?{_SIGN}(?:\d+(?:\.\d+)?|\.\d+)(?:\s*%)?"
_BRACKETED = re.compile(
    rf"(?:{_BOUND}\s*)?{_SIGN}(?:{_WHOLE})(?:\.\d+)?\s*{_MARKS}\s*"
    rf"(?:(?:/|\bof\b(?:\s+the\b)?)\s*(?:{_WHOLE})\s*)?"
    rf"[(\[]\s*(?P<inside>{_INSIDE_NUMBER}"
    rf"(?:\s*(?:to|[-,;\N{{EN DASH}}])\s*{_INSIDE_NUMBER})*)\s*[)\]]\s*{_MARKS}\s*"
)
#: A point between digits, and one that may group thousands as a decimal comma's tables do,
#: "1.234", which says nothing.
_POINT = re.compile(r"\d*\.\d+")
_GROUPED = re.compile(r"[1-9]\d{0,2}\.\d{3}")

#: The fields of a model card that count rows or events.
_MODEL_COUNTS = ("n_input", "n_used", "n_dropped", "events", "trials")


@dataclass(frozen=True)
class Small:
    """One count below the minimum: the fragment, where in it, and the count."""

    fragment: str
    where: str
    count: int


def read_fragment(path) -> dict:
    """A fragment as the file holds it, or nothing where it is not JSON: the loading of the
    results says so, as `G0`, and `package` refuses while it does."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return document if isinstance(document, dict) else {}


def count_in_cell(text: str, *, decimal_point: bool = False, alone: bool = True) -> int | None:
    """The count a table cell states, or None where it states none or several.

    `decimal_point` says the table writes a decimal point elsewhere, so that a comma in a
    share with no percent sign is a list, "4 (2,7)" a median and two quartiles, and the cell
    states no count, unless it groups thousands, "4 (1,234)". `alone` says a count with
    neither a share nor a denominator is read: in the first column, which names the rows, it
    is not. What the brackets hold may pass a hundred, a denominator "3 (412)" or a rate "3
    (125.4)", and is read so, a year "2 (2020)" with them (round 1 of #1075)."""
    found = _COUNT_CELL.fullmatch(text)
    if found is None:
        return None
    share = found.groupdict().get("share")
    if (share is not None and decimal_point and "," in share and "%" not in share
            and not _GROUPED_COMMA.fullmatch(share.strip())):
        return None
    if not alone and share is None and found.groupdict().get("over") is None:
        return None
    return int(re.sub(r"\D", "", found["count"]))


def writes_a_decimal_point(rows: list) -> bool:
    """Whether a cell of a table's rows writes a decimal point inside a count's or an
    estimate's brackets, "12 (3.5%)" or "1.2 (0.9-1.6)", one that groups no thousands
    (Basile, 2026-12-14: by the table's decimals). A decimal standing outside such brackets
    says nothing, since a date, a code, a version, a section number or the name of a row
    writes one too: "03.2018", "571.2", "R 4.3", "2.1 Alcoholic" (the fix-only round of
    #1075). A table whose decimals all stand there is read as writing none."""
    for row in rows:
        for cell in row if isinstance(row, list) else ():
            found = _BRACKETED.fullmatch(cell) if isinstance(cell, str) else None
            if found is not None and any(not _GROUPED.fullmatch(point)
                                         for point in _POINT.findall(found["inside"])):
                return True
    return False


def _whole(number: object) -> int | None:
    return number if isinstance(number, int) and not isinstance(number, bool) else None


def _small(count: int | None, minimum: int | None) -> bool:
    """Whether a count is one the custodian forbids, or any count where no `minimum` is given.
    Asked before its place is put in words: a large table has thousands of counts, and few of
    them small."""
    return count is not None and (minimum is None or 1 <= count < minimum)


def _values(document: dict) -> list[tuple[str, int]]:
    """The counts among the values, read from the file as it would be deposited."""
    out = []
    for key, spec in sorted((document.get("values") or {}).items()):
        if not isinstance(spec, dict):
            continue
        value = Value(key=key, value=spec.get("value"), display=str(spec.get("display")),
                      origin=RESULTS, unit=spec.get("unit"), role=spec.get("role"),
                      label=bool(spec.get("label")), count=spec.get("count"))  # fmt: skip
        number = value.value
        if is_count(value) and isinstance(number, (int, float)) and float(number).is_integer():
            # A count held back has no value: its display is the table's to read.
            out.append((key, int(number)))
    return out


def _cells(document: dict, minimum: int | None = None) -> list[tuple[str, int]]:
    out = []
    # A harvested table's columns outside the `counts` its entry names are no counts.
    harvested = (document.get("provenance") or {}).get("harvested")
    spec = harvested.get("spec") if isinstance(harvested, dict) else None
    counts = spec.get("counts") if isinstance(spec, dict) else None
    for key, table in sorted((document.get("tables") or {}).items()):
        columns = table.get("columns") or []
        rows = table.get("rows") or []
        point = writes_a_decimal_point(rows)
        for row_at, row in enumerate(rows, 1):
            for column_at, cell in enumerate(row, 1):
                if isinstance(counts, list) and (column_at > len(columns)
                                                 or columns[column_at - 1] not in counts):
                    continue
                count = (count_in_cell(str(cell), decimal_point=point, alone=column_at > 1)
                         if isinstance(cell, (str, int)) else None)  # fmt: skip
                if _small(count, minimum):
                    out.append((say("table {table}, row {row}, column {column}", table=key,
                                    row=row_at, column=column_at), count))  # fmt: skip
    return out


def _cards(document: dict, minimum: int) -> list[tuple[str, int]]:
    out = []
    for key, card in sorted((document.get("models") or {}).items()):
        if not isinstance(card, dict):
            continue
        for field in _MODEL_COUNTS:
            if _small(count := _whole(card.get(field)), minimum):
                out.append((say("model {model}, {field}", model=key, field=field), count))
        for variable, levels in sorted((card.get("events_by_level") or {}).items()):
            for level, number in sorted((levels or {}).items()):
                if _small(count := _whole(number), minimum):
                    out.append((say("model {model}, events_by_level {variable} {level}",
                                    model=key, variable=variable, level=level),
                                count))  # fmt: skip
    for key, card in sorted((document.get("variables") or {}).items()):
        observed = card.get("observed") if isinstance(card, dict) else None
        if isinstance(observed, dict) and _small(count := _whole(observed.get("missing")), minimum):
            out.append((say("variable {variable}, missing", variable=key), count))
    return out


def small_counts(
    project: Project, results: Results, withheld: frozenset[str] = frozenset()
) -> list[Small]:
    """Every count below the custodian's minimum in the fragments as they would be deposited,
    in the order of the fragments and of the keys; none of a fragment the package withholds."""
    minimum = minimum_cell_count(project)
    if minimum is None:
        return []
    found = []
    for fragment in sorted(results.fragments, key=lambda f: f.path.name):
        document = read_fragment(fragment.path)
        named = fragment.path.relative_to(project.root).as_posix()
        if named in withheld:
            continue
        found += small_in(document, named, minimum)
    return found


def small_in(document: dict, named: str, minimum: int) -> list[Small]:
    """Every count below the minimum in one fragment as the file holds it, named `named`:
    its values, its table cells, and its model and variable cards. `vault release` reads a
    run's fragments with it before they leave the vault."""
    values = [(key, count) for key, count in _values(document) if _small(count, minimum)]
    return [Small(named, where, count)
            for where, count in values + _cells(document, minimum) + _cards(document, minimum)]


def small_count_signable(
    project: Project, results: Results, withheld: frozenset[str] = frozenset()
) -> Signable | None:
    """The small counts as one statement the data custodian may sign off, or None where the
    fragments hold none."""
    found = small_counts(project, results, withheld)
    if not found:
        return None
    minimum = minimum_cell_count(project)
    findings = tuple(
        Finding(
            gate=GATE,
            code="package-small-count",
            message=say(
                "{file}: {where} is {count}, below the data custodian's minimum of {minimum}, "
                "and the package deposits the fragment whole",
                file=small.fragment,
                where=small.where,
                count=small.count,
                minimum=minimum,
            ),
            severity=FAIL,
            path=project.root / small.fragment,
            hint="hold it back in the analysis, as fewer than the minimum or merged with "
            "another category, and run it again",
        )
        for small in found
    )
    digest = digest_of("small-counts", minimum, [(s.fragment, s.where, s.count) for s in found])
    return Signable(ROLE, SMALL_COUNTS, digest, findings)


def settled_small_counts(
    project: Project, results: Results, withheld: frozenset[str] = frozenset()
) -> tuple[Signable | None, tuple]:
    """The signable and its findings as they stand: refused, or signed off."""
    signable = small_count_signable(project, results, withheld)
    return signable, (settle(project, signable) if signable else ())


__all__ = ["SMALL_COUNTS", "Small", "count_in_cell", "settled_small_counts", "small_counts",
           "small_in"]
