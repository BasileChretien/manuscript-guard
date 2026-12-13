"""Where in an input a value was read: the places `em.value(..., at=...)` records.

The provenance of a result named the script and the digest of each whole input, and stopped
there: a number could not be traced to the row, the line, the page or the cell it came from
(Drug_Japan D30). A place says that much, and `manuscript-guard trace` lists it beside every
number the manuscript prints and checks that the place holds the number where it can.

A place is a mapping: its `path`, one of the script's declared inputs, and one of these, or
none, which is the whole file:

- `row`: a data row of a CSV or a TSV, 1 the first row after the header, as Python's csv
  reader counts them; `column` may name a header, which narrows the row to that cell;
- `line`: a line of a text file, 1 the first, a line ended by LF, CR or both;
- `page`: a page of a PDF, 1 the first;
- `cell`: a cell of an .xlsx workbook, as Excel writes one, `Sheet1!B4`.

`computed: true` says the value was computed from that place, a share from one row, and is
not printed there: it is listed as computed, and not checked. A value with several places is
computed from them, and not checked either.

Python and R record the same mapping, its fields in the order of `FIELDS`, `computed`
written only where it is true, as `quoted` is written only where it is false.
"""

from __future__ import annotations

import numbers
import os
import re
from collections.abc import Mapping

#: The fields of a place, in the order a fragment writes them, in either language.
FIELDS = ("path", "row", "column", "line", "page", "cell", "computed")
#: What a place may name inside its file, one at the most.
KINDS = ("row", "line", "page", "cell")
#: A cell as Excel writes a reference to one: a sheet's name, in quotes or not, then `!`,
#: the column's letters in capitals and the row's number.
CELL = re.compile(r"(?P<sheet>.+)!(?P<column>[A-Z]{1,3})(?P<row>[1-9][0-9]{0,6})")


class PlaceError(ValueError):
    """A place given to `value()` is not one: a field it has no use for, or a value wrong."""


def checked_places(key: str, at: object) -> list[dict]:
    """The places `at` names, each as the fragment records it, or `PlaceError`: one mapping,
    or a list of them, each with its `path` and one of `KINDS` or none."""
    given = [at] if isinstance(at, Mapping) else at
    if isinstance(given, (str, bytes)) or not isinstance(given, (list, tuple)) or not given:
        raise PlaceError(f"{key!r}: at is a place, {{'path': ..., 'row': 4}}, or a list of "
                         f"places, not {at!r}")  # fmt: skip
    return [_place(key, one) for one in given]


def _place(key: str, given: object) -> dict:
    if not isinstance(given, Mapping):
        raise PlaceError(f"{key!r}: a place is a mapping with its path, not {given!r}")
    unknown = sorted(str(name) for name in given if name not in FIELDS)
    if unknown:
        raise PlaceError(f"{key!r}: a place has no {', '.join(unknown)}; it names its path "
                         f"and one of {', '.join(KINDS)}, or none for the whole file")  # fmt: skip
    path = given.get("path")
    if isinstance(path, os.PathLike):
        path = os.fspath(path)
    if not isinstance(path, str) or not path.strip():
        raise PlaceError(f"{key!r}: a place names the input it is in with `path`")
    named = [kind for kind in KINDS if given.get(kind) is not None]
    if len(named) > 1:
        raise PlaceError(f"{key!r}: a place is one {' or one '.join(named)}, not both; give "
                         "a list of places for several")  # fmt: skip
    place: dict = {"path": path}
    for kind in ("row", "line", "page"):
        if given.get(kind) is not None:
            place[kind] = _counted(key, kind, given[kind])
    column = given.get("column")
    if column is not None:
        if "row" not in place:
            raise PlaceError(f"{key!r}: a column narrows a row; name the row with `row`")
        if not isinstance(column, str) or not column.strip():
            raise PlaceError(f"{key!r}: a column is named by its header, as text")
        place["column"] = column
    cell = given.get("cell")
    if cell is not None:
        if not isinstance(cell, str) or not CELL.fullmatch(cell):
            raise PlaceError(f"{key!r}: a cell is written as Excel writes one, \"Sheet1!B4\", "
                             f"not {cell!r}")  # fmt: skip
        place["cell"] = cell
    computed = given.get("computed")
    if computed is not None and not isinstance(computed, bool):
        raise PlaceError(f"{key!r}: computed is True or False, not {computed!r}")
    if computed:
        place["computed"] = True
    return {field: place[field] for field in FIELDS if field in place}


def _counted(key: str, kind: str, given: object) -> int:
    """A row, a line or a page: a whole number from 1."""
    if isinstance(given, bool) or not isinstance(given, numbers.Integral) or int(given) < 1:
        raise PlaceError(f"{key!r}: a {kind} is a whole number from 1, the first, not {given!r}")
    return int(given)


def kind_of(place: Mapping) -> str | None:
    """Which of `KINDS` a place names, or None for the whole file."""
    return next((kind for kind in KINDS if kind in place), None)


def described(place: Mapping) -> str:
    """A place as a person reads it: `data/x.csv row 468 column n`, `report.pdf page 3`."""
    said = str(place.get("path", ""))
    kind = kind_of(place)
    if kind is not None:
        said += f" {kind} {place[kind]}"
    if "column" in place:
        said += f" column {place['column']}"
    if place.get("computed"):
        said += " (computed)"
    return said


def sheet_and_cell(cell: str) -> tuple[str, str]:
    """The sheet's name and the cell's reference of `Sheet1!B4`, a name in quotes read as
    Excel writes it, `'My sheet'!B4`, its quotes doubled inside."""
    sheet, _bang, reference = cell.rpartition("!")
    if len(sheet) >= 2 and sheet.startswith("'") and sheet.endswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    return sheet, reference


__all__ = ["CELL", "FIELDS", "KINDS", "PlaceError", "checked_places", "described", "kind_of",
           "sheet_and_cell"]  # fmt: skip
