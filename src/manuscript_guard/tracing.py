"""Every number the manuscript prints, with the document and the place it came from: what
`manuscript-guard trace` lists, and checks where the place can be read.

A results value names its places with `em.value(..., at=...)` (`places.py`). Each binding
the manuscript prints, in the main text and the supplement, is a row: where the binding
stands, the key, what it prints, its places, and a state:

- **checked**: a value from one place, not `computed`, whose place holds it;
- **mismatch**: its one place does not hold it, or cannot be read as the place it names;
- **computed, not checked**: a value from several places, or from one marked `computed`;
- **not checked**: a place that is a whole file;
- **not checked: no pdftotext**: a PDF's page, with no pdftotext to read it;
- **no place given**: a value emitted with no `at`;
- **checked by check (G7)**: a value of the literature, its stored source G7 reads;
- **no such value**: a binding of no key the results or the ledger hold, which `check` fails.

A place holds a value where its text states the value's printed form, or the emitted value's
digits grouped in threes by a comma, by a space or not at all, each read as G7 reads a
number in a quote (`literature.sources.states_value`): as a whole, "3.4" not in "13.42".
The text of a place is a CSV's or a TSV's row, its cells parted by " | ", or its one cell
where `column` names it; a text file's line; a PDF's page as pdftotext reads it laid out; an
.xlsx cell's value (`xlsx.cell_texts`).

Nothing here is a gate: `check` reads no place, and a mismatch is `trace`'s exit 1 alone.
Values are not computed again from their rows (Drug_Japan D30; DESIGN.md, Known gaps).
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import subprocess
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.findings import cut
from manuscript_guard.other_computers import other_computer
from manuscript_guard.places import described, kind_of, sheet_and_cell

CHECKED = "checked"
MISMATCH = "mismatch"
COMPUTED = "computed, not checked"
WHOLE_FILE = "not checked"
NO_PDFTOTEXT = "not checked: no pdftotext"
NO_PLACE = "no place given"
BY_G7 = "checked by check (G7)"
NO_SUCH_VALUE = "no such value"
#: The states in the order the summary counts them.
STATES = (CHECKED, MISMATCH, COMPUTED, WHOLE_FILE, NO_PDFTOTEXT, NO_PLACE, BY_G7, NO_SUCH_VALUE)
#: The fields of a row, in the order `--json`, `--csv` and `--xlsx` give them.
FIELDS = ("file", "line", "binding", "printed", "value", "places", "state", "detail")
#: The namespaces a row is made for.
NAMESPACES = ("results", "lit")
#: How a row's cells are parted in the text of a CSV's row.
CELLS_APART = " | "
#: The most characters of a place's text a mismatch quotes.
QUOTED_AT_MOST = 160
#: A plain number as `repr` and `str` write one: its sign, its whole part and its decimals.
_PLAIN = re.compile(r"(?P<sign>-?)(?P<whole>\d+)(?P<decimals>\.\d+)?")
#: A gap between the columns of a table written as text, a line's or a page laid out: a tab,
#: or two spaces or more. G7 folds the spaces, and reads "1.005  1 278 354" as one number
#: grouped by spaces (`holds`).
_COLUMN_GAP = re.compile(r"[ \t]*\t[ \t]*| {2,}")


class Unread(Exception):
    """The place cannot be read as the place it names: no such file, row, line, page or
    cell, or a file that cannot be read so."""


class NoPdftotext(Exception):
    """No pdftotext is there to read a PDF's page."""


@dataclass(frozen=True)
class TraceRow:
    """One binding the manuscript prints, where it stands and what came of its places."""

    file: str
    line: int
    binding: str
    printed: str
    value: object
    places: tuple[dict, ...] = field(default=())
    state: str = NO_PLACE
    detail: str = ""

    def as_dict(self) -> dict:
        return {"file": self.file, "line": self.line, "binding": self.binding,
                "printed": self.printed, "value": self.value, "places": list(self.places),
                "state": self.state, "detail": self.detail}  # fmt: skip


# ---------------------------------------------------------------------------- the rows


def trace_rows(project, *, quoted: bool = True) -> list[TraceRow]:
    """A row for each binding of a results value or a literature value the manuscript
    prints, in the main text and the supplement, in the order the files are read. `quoted`:
    whether a place that does not hold its number is said with what it does hold."""
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.deposit.bound import bound_rows

    namespace, results, _literature, _report = load_namespace(project)
    read = {fragment.path: frozenset(str(entry.get("path")) for entry in fragment.inputs
                                     if isinstance(entry, dict))
            for fragment in results.fragments}  # fmt: skip
    rows = []
    for bound in bound_rows(project, NAMESPACES):
        reference = f"{bound.namespace}.{bound.key}"
        value = namespace.get(reference)
        if value is None:
            rows.append(TraceRow(bound.file, bound.line, reference, "", None,
                                 state=NO_SUCH_VALUE))  # fmt: skip
        elif bound.namespace == "lit":
            rows.append(TraceRow(bound.file, bound.line, reference, value.display, value.value,
                                 _stored_source(project, value), BY_G7))  # fmt: skip
        else:
            state, detail = state_of(project.root, value.at, value.display, value.value,
                                     inputs=read.get(value.source, frozenset()), quoted=quoted)
            rows.append(TraceRow(bound.file, bound.line, reference, value.display, value.value,
                                 tuple(value.at), state, detail))  # fmt: skip
    return rows


def _stored_source(project, value) -> tuple[dict, ...]:
    """Where a literature value's copy is kept, as G7 reads it, with the ledger's locator."""
    detail = value.detail or {}
    source = str(detail.get("source_file") or "").strip()
    if not source:
        return ()
    folder = project.path("literature")
    try:
        shown = (folder / source).relative_to(project.root).as_posix()
    except ValueError:
        shown = (folder / source).as_posix()
    locator = str(detail.get("locator") or "").strip()
    return ({"path": shown, **({"locator": locator} if locator else {})},)


def state_of(root: Path, at: tuple[dict, ...] | list[dict], printed: str,
             value: object, inputs: frozenset[str] | None = None, *,
             quoted: bool = True) -> tuple[str, str]:  # fmt: skip
    """What `trace` says of a value with the places `at`, and why where it says more. Where
    `inputs` gives the files its results record reading, a place in another file, which a
    fragment edited by hand may name, is not read and nothing of it is quoted. Nor is anything
    of any place where `quoted` is false: a row of the data can be a patient's."""
    if not at:
        return NO_PLACE, ""
    if len(at) > 1 or any(place.get("computed") for place in at):
        return COMPUTED, ""
    (place,) = at
    if kind_of(place) is None:
        return WHOLE_FILE, ""
    if inputs is not None and str(place["path"]) not in inputs:
        return WHOLE_FILE, f"{place['path']} is no input its results record reading"
    if other_computer(str(place["path"]), root):
        return WHOLE_FILE, f"{place['path']} is on another computer, and is not looked for"
    try:
        texts = place_texts(root, place)
    except NoPdftotext:
        return NO_PDFTOTEXT, ""
    except Unread as why:
        return MISMATCH, f"{described(place)}: {why}"
    if holds(texts, printed, value):
        return CHECKED, ""
    return MISMATCH, _not_held(place, texts if quoted else None, printed)


def _not_held(place: Mapping, texts: list[str] | None, printed: str) -> str:
    if kind_of(place) == "page":
        return f"{described(place)} does not print {printed}"
    if texts is None:
        return f"{described(place)} does not hold {printed}"
    shown = " ".join(texts[0].split()) if texts else ""
    if len(shown) > QUOTED_AT_MOST:
        shown = cut(shown, QUOTED_AT_MOST - 3) + "..."
    return f"{described(place)} holds " + repr(shown) + f", not {printed}"


# --------------------------------------------------------------- what a place holds


def holds(texts: list[str], printed: str, value: object) -> bool:
    """Whether a place's text states the value: its printed form, or its digits however they
    are grouped (`forms`), as G7 reads a number in a quote. The text is read as it is and
    with its columns parted where a tab or two spaces or more part them (`_COLUMN_GAP`), so
    that a count held with spaces after another number of its row, "1.005  1 278 354", is
    found in its column, where G7 would read the two as one number."""
    parted = [_COLUMN_GAP.sub(CELLS_APART, text) for text in texts]
    read = list(dict.fromkeys([*texts, *parted]))
    return any(_stated(text, form) for text in read for form in forms(printed, value))


#: What continues a number past where a value's form ends (`_stated`): a comma and a digit,
#: or a decimal mark, a point or the middle dot the Lancet journals print, and a digit, but
#: not a fraction of zeros alone, which a whole number has, "12.0" as pandas writes it in a
#: column with a gap. "12.5", "12·5" and "12,000" are read for 12 at a place, and so are
#: "12.0.1" and "12.000.000", whose zeros a point or a middle dot and a digit follow; a comma
#: after them ends the number, "(12.0,14.2)".
_CONTINUED = re.compile(r"[.\u00b7](?!0+(?![0-9]|[.\u00b7][0-9]))[0-9]|,[0-9]")
#: What continues a number from before where a value's form starts, at the end of the text
#: before it: a digit, alone or and a point, a comma or a middle dot, "9·12" read for 12 at a
#: place (`_stated`). G7's `_NOT_BEFORE` refuses all but the middle dot, in the text it reads.
_CONTINUING = re.compile(r"[0-9][.,\u00b7]?\Z")


def _stated(text: str, form: str) -> bool:
    """Whether `text` states `form` as G7 reads a number in a quote (`_value_in`), the number
    starting and ending where the form does. G7 refuses a digit after it, and lets a decimal
    mark or a comma and a digit after it through, and a digit and a middle dot before it; at
    a place, "12.5", "12·5", "12,000" and "9·12" are other numbers than 12, and each match so
    continued is passed over for the next, overwritten so that it is not found again. What is
    before and after each match is read in the text as written, so that the digits of the
    one passed over still continue the next: "12·12" and "12,12" do not hold 12. "12.0" is
    12."""
    from manuscript_guard.literature.sources import _value_in, normalise

    value = normalise(form)
    if not value:
        return False
    written = read = normalise(text)
    while (found := _value_in(read, value)) is not None:
        start, end = found.span()
        after = _CONTINUED.match(written, end)
        before = _CONTINUING.search(written, max(0, start - 2), start)
        if not after and not before:
            return True
        read = read[:start] + "\0" * (end - start) + read[end:]
    return False


def forms(printed: str, value: object) -> list[str]:
    """The forms a place may print a value in: its printed form, then the emitted value's
    digits as Python writes them (`_written`), grouped in threes by a comma, by a space and
    not at all where the whole part has four digits or more. A value that is no number has
    its printed form alone."""
    found = [printed] if printed.strip() else []
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return found
    if isinstance(value, float) and not math.isfinite(value):
        return found
    for written in _written(value):
        plain = _PLAIN.fullmatch(written)
        if plain is None:  # 1e+16
            found.append(written)
            continue
        whole, decimals = plain.group("whole"), plain.group("decimals") or ""
        groups = [whole[max(0, end - 3) : end] for end in range(len(whole), 0, -3)][::-1]
        found += [plain.group("sign") + mark.join(groups) + decimals for mark in ("", ",", " ")]
    return list(dict.fromkeys(found))


def _written(value: int | float) -> list[str]:
    """A number as Python writes it, and a float with no fraction, 1278354.0 as pandas gives
    a sum or a column with a gap, as its whole number first, which a place prints."""
    if isinstance(value, int):
        return [str(value)]
    if value.is_integer():
        return [str(int(value)), repr(value)]
    return [repr(value)]


def place_texts(root: Path, place: Mapping) -> list[str]:
    """The text a place holds, as each kind of place is read: the ways a cell holds its value,
    one text for the rest. Raises `Unread`, or `NoPdftotext` for a page."""
    path = Path(place["path"])
    full = path if path.is_absolute() else root / path
    if not full.is_file():
        raise Unread(f"there is no file {place['path']}")
    kind = kind_of(place)
    if kind == "row":
        return [_csv_row(full, int(place["row"]), place.get("column"))]
    if kind == "line":
        return [_line(full, int(place["line"]))]
    if kind == "page":
        return [_page(full, int(place["page"]))]
    if kind == "cell":
        return _cell(full, str(place["cell"]))
    raise Unread("it names no row, line, page or cell")


def _delimiter(path: Path) -> str:
    """A TSV's cells are parted by a tab, a CSV's by a comma."""
    return "\t" if path.suffix.lower() in (".tsv", ".tab") else ","


def _csv_row(path: Path, row: int, column: str | None) -> str:
    """Data row `row` of a CSV or a TSV, 1 the first after the header, as Python's csv reader
    reads them; its cell under `column` where one is named."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter=_delimiter(path))
            header = next(reader, None)
            if header is None:
                raise Unread("the file is empty")
            found = None
            count = 0
            for count, cells in enumerate(reader, start=1):  # noqa: B007 - the count is said
                if count == row:
                    found = cells
                    break
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        what = "a TSV" if _delimiter(path) == "\t" else "a CSV"
        raise Unread(f"it cannot be read as {what} ({exc})") from None
    if found is None:
        raise Unread(f"the file has {count} data row{'' if count == 1 else 's'}")
    if column is None:
        return CELLS_APART.join(found)
    names = [name.strip() for name in header]
    if column.strip() not in names:
        raise Unread(f"no column of the header is named {column!r}")
    at = names.index(column.strip())
    return found[at] if at < len(found) else ""


def _lines(text: str) -> list[str]:
    """A text's lines, each ended by LF, by CR or by the two, as an editor counts them."""
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _line(path: Path, line: int) -> str:
    try:
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
    except OSError as exc:
        raise Unread(f"it cannot be read ({exc.strerror or exc})") from None
    lines = _lines(text)
    if lines and lines[-1] == "":
        lines = lines[:-1]
    if line > len(lines):
        raise Unread(f"the file has {len(lines)} line{'' if len(lines) == 1 else 's'}")
    return lines[line - 1]


def _page(path: Path, page: int) -> str:
    """Page `page` of a PDF as pdftotext reads its text layer, laid out, as G7 reads a PDF:
    the pdftotext that reads a PDF's lines (`pdf_program.program`), the first on PATH that
    runs, else the one `MANUSCRIPT_GUARD_POPPLER` names."""
    from manuscript_guard import pdf_program
    from manuscript_guard.proof.reading import PDFTOTEXT_SECONDS

    found = pdf_program.program()
    if found is None:
        raise NoPdftotext
    text = _pdftotext(found, path, ["-f", str(page), "-l", str(page)], page, PDFTOTEXT_SECONDS)
    if text.strip():
        return text
    # Xpdf's pdftotext gives nothing, and no error, for a page past the last: the pages are
    # counted, by the form feed after each, only where the page asked for gave no text.
    pages = _pdftotext(found, path, [], page, PDFTOTEXT_SECONDS).count("\f")
    if page > pages:
        raise Unread(f"the PDF has {pages} page{'' if pages == 1 else 's'}")
    raise Unread(f"page {page} has no text layer pdftotext reads")


def _pdftotext(found: str, path: Path, pages: list[str], page: int, seconds: int) -> str:
    try:
        done = subprocess.run(
            [found, *pages, "-layout", "-enc", "UTF-8", str(path), "-"],
            capture_output=True, timeout=seconds, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise Unread(f"pdftotext did not answer within {seconds} seconds") from None
    except OSError as exc:
        raise Unread(f"{found} could not be run ({exc.strerror or exc})") from None
    if done.returncode != 0:
        said = cut(" ".join(done.stderr.decode("utf-8", errors="replace").split()), 200)
        raise Unread(f"pdftotext could not read page {page} (exit {done.returncode}"
                     + (": " + said if said else "") + ")")  # fmt: skip
    return done.stdout.decode("utf-8", errors="replace")


def _cell(path: Path, cell: str) -> list[str]:
    from manuscript_guard.safexml import UnsafeDocument
    from manuscript_guard.xlsx import WorkbookError, cell_texts

    sheet, reference = sheet_and_cell(cell)
    try:
        return cell_texts(path, sheet, reference)
    except (WorkbookError, UnsafeDocument) as exc:
        raise Unread(str(exc)) from None


# ------------------------------------------------------------------------------ output


def counts(rows: list[TraceRow]) -> Counter:
    return Counter(row.state for row in rows)


def mismatched(rows: list[TraceRow]) -> bool:
    return any(row.state == MISMATCH for row in rows)


def _places_text(places: tuple[dict, ...] | list[dict]) -> str:
    said = []
    for place in places:
        text = described(place)
        if place.get("locator"):
            text += f" ({place['locator']})"
        said.append(text)
    return "; ".join(said)


def _value_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def table_lines(rows: list[TraceRow]) -> list[str]:
    """The printed table: where each binding stands, what it binds and prints, its places,
    its state; then how many rows are in each state."""
    if not rows:
        return ["the manuscript binds no results value and no literature value: nothing to trace"]
    cells = [(f"{row.file}:{row.line}", row.binding, row.printed,
              _places_text(row.places) or "-",
              row.state + (f": {row.detail}" if row.detail else "")) for row in rows]  # fmt: skip
    widths = [min(40, max(len(cell[at]) for cell in cells)) for at in range(4)]
    lines = ["  ".join(cell[at].ljust(widths[at]) for at in range(4)) + "  " + cell[4]
             for cell in cells]  # fmt: skip
    counted = counts(rows)
    summary = ", ".join(f"{counted[state]} {state}" for state in STATES if counted[state])
    lines.append("")
    lines.append(f"{len(rows)} binding{'' if len(rows) == 1 else 's'}: {summary}")
    return lines


def as_json(rows: list[TraceRow]) -> str:
    return json.dumps([row.as_dict() for row in rows], indent=2, ensure_ascii=False)


def flat(row: TraceRow) -> list[object]:
    """A row as the master file's cells, in the order of `FIELDS`."""
    return [row.file, row.line, row.binding, row.printed,
            row.value if isinstance(row.value, (int, float)) and not isinstance(row.value, bool)
            else _value_text(row.value),
            _places_text(row.places), row.state, row.detail]  # fmt: skip


#: What a spreadsheet opening a CSV takes for the start of a formula.
_FORMULA = re.compile(r"[=@\t\r+-]")
#: A cell that is wholly a number, which a sign may lead: "-1.5", "+1,200", "-.5", "-5%",
#: "1e-5". "-3-5" and "-2+3+cmd|' /C calc'!A0" are not.
_NUMBER_CELL = re.compile(r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?%?")


def _guarded(cell: object) -> object:
    """A CSV's text cell with a quote before what a spreadsheet would take for a formula, a
    place's text from someone else's file among them: any cell an `=`, an `@`, a tab, a
    carriage return or a sign begins, but a number, "-1.5", as it is."""
    if isinstance(cell, str) and _FORMULA.match(cell) and not _NUMBER_CELL.fullmatch(cell):
        return "'" + cell
    return cell


def write_csv(path: Path, rows: list[TraceRow]) -> None:
    """The rows as the master file, a CSV of `FIELDS`, in UTF-8, each line ended by LF."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(FIELDS)
    for row in rows:
        writer.writerow([_guarded(cell) for cell in flat(row)])
    path.write_bytes(buffer.getvalue().encode("utf-8"))


def write_xlsx(path: Path, rows: list[TraceRow]) -> None:
    """The rows as a workbook of one sheet, `Trace`, line and value as numbers where they
    are, the rest as text (`xlsx.write_workbook`)."""
    from manuscript_guard.xlsx import write_workbook

    write_workbook(path, {"Trace": [list(FIELDS), *(flat(row) for row in rows)]})


__all__ = ["BY_G7", "CHECKED", "COMPUTED", "FIELDS", "MISMATCH", "NO_PDFTOTEXT", "NO_PLACE",
           "NO_SUCH_VALUE", "STATES", "WHOLE_FILE", "TraceRow", "as_json", "forms", "holds",
           "place_texts", "state_of", "table_lines", "trace_rows", "write_csv",
           "write_xlsx"]  # fmt: skip
