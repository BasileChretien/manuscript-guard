"""The search log: the searches a paper rests on, and each run of one.

`literature/searches.yaml` is kept by the authors: what is asked, where, exactly as it is run.
Each time a person runs a search, `record search` files the run (DESIGN.md, "A review's flow
diagram is counted from its records"):

- `literature/searches/<search>-<n>.yaml`, the run: the search as it was that day, who ran it,
  how many records the source showed, and the files it gave. Sealed by `run_sha256`.
- `literature/searches/<search>-<n>.csv`, a row for each record of those files, in the nine
  columns of `literature/exports.py`. The run seals what the columns say, and not the bytes, so
  a clone with other line endings holds the same rows.
- `literature/searches/exports/`, the files as they came. They hold abstracts, which are their
  publishers' text, so the folder keeps itself out of git.

**The count the source showed is held to the files.** A database limits how many records one
export may hold, and a file cut short is easy to miss. So a run whose files hold more records or
fewer is refused until the person who ran it says why.

**A run is a person's.** The tool cannot ask these sources, and a model's name under one would
be its word for what a database showed. What the tool asks by itself is a later part.
"""

from __future__ import annotations

import codecs
import csv
import hashlib
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.contracts._schema import ContractError, read_structured, read_text, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.currency.records import _digest, _sealed, _write_new, sealed_digest
from manuscript_guard.findings import Finding, Report
from manuscript_guard.literature.exports import (
    COLUMNS,
    CSV,
    PUBMED,
    RIS,
    Export,
    Row,
    UnreadableExport,
    long_cells,
    read_export,
)
from manuscript_guard.literature.recording import NotRecorded
from manuscript_guard.said import say

SEARCHES_FILE = "searches.yaml"
FOLDER, EXPORTS = "searches", "exports"
RUN_SCHEMA = "manuscript-guard/search-run/1"
SEAL = "run_sha256"
HAND = "hand"
#: The end of a copy's name, by its format and not by the name it came under.
_SUFFIX = {RIS: ".ris", PUBMED: ".nbib", CSV: ".csv"}
#: What a run takes from the list, as the search was that day.
_OF_THE_SEARCH = ("source", "platform", "kind", "strategy", "limits", "written_by", "checked_by")
_RUN_NAME = re.compile(r"([a-z][a-z0-9_]*)-([1-9][0-9]*)")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
#: What tells a run, of any version, and a run's rows from another file of the folder.
_RUN_SAYS = RUN_SCHEMA.rpartition("/")[0].encode() + b"/"
_ROWS_SAY = ",".join(COLUMNS).encode()
_HEADER = ("# Written by `manuscript-guard record search`, and never edited: a search run again\n"
           "# is a further record. `run_sha256` seals it, and `rows_sha256` the rows beside it.\n"
           )  # fmt: skip
GITIGNORE = (
    "# Written by `manuscript-guard record search`. An export holds the abstracts of the\n"
    "# works found, which are their publishers' text: it stays out of git unless you take\n"
    "# this file away.\n"
    "*\n"
    "!.gitignore\n"
)


@dataclass(frozen=True)
class Search:
    """One search of the list: `said` is all the list says of it."""

    id: str
    said: Mapping[str, Any]

    @property
    def strategy(self) -> str:
        return str(self.said["strategy"])


@dataclass(frozen=True)
class Run:
    """A run on file, by its file: its record where one is read, and what is wrong with it or
    with its rows where something is."""

    path: Path
    record: Mapping[str, Any] | None
    problem: str | None = None

    @property
    def search(self) -> str:
        found = _RUN_NAME.fullmatch(self.path.stem)
        return found[1] if found else self.path.stem


def searches_path(project: Project) -> Path:
    return project.path("literature") / SEARCHES_FILE


def runs_folder(project: Project) -> Path:
    return project.path("literature") / FOLDER


# ------------------------------------------------------------------------- what is on file


def read_searches(project: Project) -> tuple[tuple[Search, ...] | None, Report]:
    """The list, held to its schema, and what stopped it being read. No file is no list and no
    finding. Two searches of one id are a list out of shape."""
    path = searches_path(project)
    try:
        document = read_structured(path)
    except ContractError as exc:
        return None, Report((Finding(
            gate="G0", code="schema-violation", path=path,
            message=say("the list of searches cannot be read: {why}", why=str(exc)),
            hint="see the searches schema"),))  # fmt: skip
    if document is None:
        return None, Report()
    report = validate(document, "searches", path)
    if not report.ok or not isinstance(document, dict):
        return None, report
    listed = tuple(Search(one["id"], one) for one in document["searches"])
    ids = [one.id for one in listed]
    twice = sorted({one for one in ids if ids.count(one) > 1})
    if twice:
        return None, Report(tuple(Finding(
            gate="G0", code="schema-violation", path=path,
            message=say("searches: the id {id} is given to more than one search", id=one),
            hint="give each search an id of its own: one run again is the same search")
            for one in twice))  # fmt: skip
    return listed, report


def read_runs(project: Project) -> list[Run]:
    """Every run on file, in the order of their names, each held to its seal, to its name and to
    its rows; and rows that stand without a run. Either is known by what it says it is: a paper
    may keep files of its own in the folder."""
    folder = runs_folder(project)
    if not folder.is_dir():
        return []
    runs = [_read_run(path) for path in sorted(folder.glob("*.yaml"), key=_in_order)
            if _RUN_SAYS in _said(path)]  # fmt: skip
    sealed = {run.path.stem for run in runs}
    alone = [Run(path, None, say("no run that seals it stands beside it"))
             for path in sorted(folder.glob("*.csv")) if path.stem not in sealed
             and _said(path).splitlines()[:1] == [_ROWS_SAY]]  # fmt: skip
    return [*runs, *alone]


def _said(path: Path) -> bytes:
    """What a file holds. One that cannot be read says nothing, and where it was a run the rows
    it sealed are then said to stand alone."""
    try:
        return path.read_bytes().removeprefix(codecs.BOM_UTF8)
    except OSError:
        return b""


def _in_order(path: Path) -> tuple[str, int]:
    found = _RUN_NAME.fullmatch(path.stem)
    return (found[1], int(found[2])) if found else (path.stem, 0)


def _read_run(path: Path) -> Run:
    read = _sealed(path, "search-run", SEAL)
    if read.problem is not None or read.record is None:
        return Run(path, read.record, read.problem)
    record = read.record
    if path.stem != f"{record['search']}-{record['number']}":
        # A copy keeps its seal, and its records would count twice.
        return Run(path, record, say("it is the record of run {number} of {search}, under another "
                                     "name", number=record["number"], search=record["search"]))
    return Run(path, record, _rows_problem(path.with_suffix(".csv"), record))


def _rows_problem(path: Path, record: Mapping[str, Any]) -> str | None:
    if not path.is_file():
        return say("{name}, the rows it seals, is gone", name=path.name)
    try:
        rows = read_rows(path)
    except ContractError as exc:
        return str(exc)
    if rows is None:
        return say("{name} is not the rows it seals", name=path.name)
    if len(rows) != record["records_read"] or rows_digest(rows) != record["rows_sha256"]:
        return say("{name} no longer holds the rows it seals", name=path.name)
    return None


def read_rows(path: Path) -> list[Row] | None:
    """The rows beside a run, or None where the file is not in its nine columns."""
    try:
        with long_cells():
            cells = list(csv.reader(io.StringIO(read_text(path).removeprefix("\N{BOM}"))))
    except csv.Error:
        return None
    if not cells or cells[0] != list(COLUMNS) or any(len(one) != len(COLUMNS) for one in cells):
        return None
    return [Row(*one) for one in cells[1:]]


def rows_digest(rows: Iterable[Row]) -> str:
    """The digest of what the rows say, column by column, whatever the bytes of their file."""
    return _digest([list(row) for row in rows])


def explained(record: Mapping[str, Any]) -> bool:
    """Whether a run's two counts agree, or the person who ran it says why they do not."""
    from manuscript_guard.gates.literature import _MODEL_NAME
    from manuscript_guard.literature.topics import NO_REASON, says_nothing

    return record["records"] == record["records_read"] or not (
        says_nothing(record.get("why"), NO_REASON) or _MODEL_NAME.search(record["run_by"]))


# --------------------------------------------------------------------------- filing a run


@dataclass(frozen=True)
class _Given:
    """A file as it was given: its name, its bytes, and what was read of it."""

    name: str
    data: bytes
    export: Export

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def record_search(project: Project, given: Mapping[str, Any]) -> tuple[Path, dict[str, Any]]:
    """File a run of the search `given["search"]`: `records` (what the source showed), `on` (the
    day), `as_` (who ran it), the `file`s it gave, and `why` where the counts differ. Gives back
    the record and where it is; `NotRecorded`, with nothing written, where it is not whole or
    `check` would fail it."""
    search = _listed(project, given["search"])
    by, day = _person(given["as_"]), _day(given["on"])
    if given["records"] < 0:
        raise NotRecorded("--records is how many the source showed: 0, or more")
    files = _read_files(given.get("file") or ())
    rows = [row for one in files for row in one.export.rows]
    record = {
        "schema": RUN_SCHEMA, "search": search.id, "asked_by": HAND,
        **{name: search.said[name] for name in _OF_THE_SEARCH if name in search.said},
        "searched_on": day, "run_by": by, "records": given["records"],
    }  # fmt: skip
    why = " ".join((given.get("why") or "").split())
    _hold_count(search, record, len(rows), why, given.get("why") is not None)
    _hold_new(project, record, files)
    return _file(project, record, files, rows, why)


def _listed(project: Project, wanted: str) -> Search:
    listed, report = read_searches(project)
    path = searches_path(project)
    shown = path.relative_to(project.root).as_posix() if path.is_relative_to(project.root) \
        else path.as_posix()  # fmt: skip
    if not report.ok:
        raise NotRecorded(report.render(project.root))
    if listed is None:
        raise NotRecorded(f"there is no {shown}: write the search there first, with its id, its "
                          "source and its strategy exactly as it was run")  # fmt: skip
    found = next((one for one in listed if one.id == wanted), None)
    if found is None:
        raise NotRecorded(f"{shown} has no search `{wanted}`; it has "
                          + ", ".join(one.id for one in listed))  # fmt: skip
    return found


def _person(by: str) -> str:
    from manuscript_guard.gates.literature import _MODEL_NAME

    if not by.strip():
        raise NotRecorded("--as names the person who ran the search")
    if _MODEL_NAME.search(by):
        raise NotRecorded(f"{by!r} cannot file a search by hand: it is a person's word for what "
                          "they searched and what the source showed. A person whose own name holds "
                          "a model's gives initials, as C. Bernard")  # fmt: skip
    return " ".join(by.split())


def _day(on: str) -> str:
    try:
        day = date.fromisoformat(on) if _DAY.fullmatch(on) else None
    except ValueError:
        day = None
    if day is None:
        raise NotRecorded("--on is the day it ran, as YYYY-MM-DD")
    if day > date.today():
        raise NotRecorded(f"--on {on} is after today")
    return on


def _read_files(paths: Iterable[Path]) -> list[_Given]:
    read: list[_Given] = []
    for path in map(Path, paths):
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise NotRecorded(f"{path} cannot be read: {exc.strerror or exc}") from None
        if any(one.data == data for one in read):
            raise NotRecorded(f"{path.name} is given twice, or two files hold the same")
        try:
            read.append(_Given(path.name, data, read_export(data, path.name)))
        except UnreadableExport as exc:
            raise NotRecorded(str(exc)) from None
    return read


def _hold_count(search: Search, record: Mapping[str, Any], read: int, why: str, said: bool) -> None:
    """The count the source showed held to the files, or explained."""
    from manuscript_guard.literature.topics import NO_REASON, says_nothing

    if said and says_nothing(why, NO_REASON):
        raise NotRecorded(f"--why {why!r} gives no reason: say what makes the two counts differ")
    if read == record["records"] or why:
        return
    shown = record["records"]
    raise NotRecorded(
        f"{search.said['source']} showed {shown} record{'' if shown == 1 else 's'}, and {read} "
        f"{'was' if read == 1 else 'were'} read from the files given. A source limits how many "
        "records one export may hold: export the rest and give each file with --file. Where the "
        "files are whole, --why says what makes them differ, as a source that leaves duplicates "
        "out when it exports")  # fmt: skip


def _hold_new(project: Project, record: Mapping[str, Any], files: list[_Given]) -> None:
    """Refuse a run filed already: the same search, on the same day, with the same files, in
    whatever order they were given."""
    same = ("search", "searched_on", "strategy")
    given = sorted(one.sha256 for one in files)
    for run in read_runs(project):
        held = run.record
        if held is not None and all(held[name] == record[name] for name in same) \
                and sorted(one["sha256"] for one in held["files"]) == given:  # fmt: skip
            raise NotRecorded(
                f"this run is recorded already, as {run.path.stem}. Where it was recorded wrongly, "
                f"take {run.path.name} and its rows away first")  # fmt: skip


def _file(project: Project, record: dict[str, Any], files: list[_Given], rows: list[Row],
          why: str) -> tuple[Path, dict[str, Any]]:  # fmt: skip
    """Write the exports, the rows, then the run, which is what makes the others count. Where one
    cannot be written, those before it are taken away."""
    folder = runs_folder(project)
    number = _next(folder, record["search"])
    name = f"{record['search']}-{number}"
    names = [f"{name}{'' if len(files) == 1 else f'-{at}'}{_SUFFIX[one.export.format]}"
             for at, one in enumerate(files, 1)]  # fmt: skip
    whole = {
        "schema": record["schema"], "search": record["search"], "number": number, **record,
        "files": [{"name": kept, "format": one.export.format, "sha256": one.sha256,
                   "records": len(one.export.rows)}
                  for kept, one in zip(names, files, strict=True)],
        "records_read": len(rows), **({"why": why} if why else {}),
        "rows_sha256": rows_digest(rows),
    }  # fmt: skip
    whole[SEAL] = sealed_digest(whole, SEAL)
    path = folder / f"{name}.yaml"
    report = validate(whole, "search-run", path)
    if not report.ok:
        raise NotRecorded("; ".join(finding.message for finding in report.failures))
    written: list[Path] = []
    try:
        for kept, one in zip(names, files, strict=True):
            _write(folder / EXPORTS / kept, one.data, written)
        _write(path.with_suffix(".csv"), _as_csv(rows), written)
        text = yaml.dump(whole, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)
        _write_new(path, _HEADER + text)
    except BaseException:
        for one in written:
            one.unlink(missing_ok=True)
        raise
    return path, whole


class _Dumper(yaml.SafeDumper):
    """Writes a text of several lines line by line, as a strategy is read."""


def _lines(dumper: yaml.SafeDumper, text: str) -> yaml.Node:
    style = "|" if "\n" in text else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", text, style=style)


_Dumper.add_representer(str, _lines)


def _next(folder: Path, search: str) -> int:
    """A number no run of the search has had, as far as the folder shows: after the last one,
    of a run, of its rows or of what it brought."""
    named = [found for path in (*folder.glob("*"), *(folder / EXPORTS).glob("*"))
             if (found := re.match(r"([a-z][a-z0-9_]*)-([1-9][0-9]*)(?=[.-])", path.name))
             and found[1] == search]  # fmt: skip
    return max((int(found[2]) for found in named), default=0) + 1


def _write(path: Path, data: bytes, written: list[Path]) -> None:
    """Write a file that is not there yet, and note it."""
    if path.parent.name == EXPORTS and not (path.parent / ".gitignore").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        (path.parent / ".gitignore").write_bytes(GITIGNORE.encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        written.append(path)
        handle.write(data)


def _as_csv(rows: Iterable[Row]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


__all__ = [
    "EXPORTS", "FOLDER", "SEARCHES_FILE", "Run", "Search", "explained", "read_rows", "read_runs",
    "read_searches", "record_search", "rows_digest", "runs_folder", "searches_path",
]  # fmt: skip
