"""G7, from the RRID records: each RRID the manuscript types is one the resolver knows, and a
cell line it names is not one Cellosaurus marks problematic.

`manuscript-guard lookup --resources` asks the RRID resolver about each RRID the main text
and the supplement type, Cellosaurus too for a cell line, and writes what they said to
`literature/rrids/` (`rrids.py`, `lookup/resources.py`). This reads those records and asks
nobody. Each finding stands at the first place the RRID is typed, and a record of an RRID
the manuscript no longer types is not read. What it says, each a warning at every stage, as
G7's own `lookup-missing` is, so that none fails a paper (Basile, 2026-11-12):

* `rrid-not-looked-up`: an RRID with no record. An answer that did not come is never
  written, so this is also what an outage leaves;
* `rrid-unresolved`: the resolver answered that it knows no such RRID;
* `cell-line-problematic`: Cellosaurus marks the line problematic, its comment quoted;
* `rrid-record-edited` and `rrid-record-misfiled`: a record changed by hand since it was
  written, or one that is another RRID's, which is then not read.

A record that is no RRID record fails as every contract does (`schema-violation`). A
resource the manuscript names with no RRID is not looked for: the author refused a presence
check of that kind.
"""

from __future__ import annotations

from typing import Any

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.rrids import (
    ABSENT,
    SCHEMA_NAME,
    Typed,
    digest_holds,
    first_places,
    record_path,
    typed,
)
from manuscript_guard.said import say

GATE = "G7"
_AGAIN = say("`manuscript-guard lookup --resources --again` asks the resolver again")


def _finding(code: str, message: str, places: list[Typed], hint: str) -> Finding:
    return Finding(gate=GATE, code=code, message=message, path=places[0].path,
                   line=places[0].line, hint=hint, severity=WARN)  # fmt: skip


def _record(project: Project, rrid: str, places: list[Typed]) -> tuple[dict | None, Report]:
    """The RRID's record, or what stops it being read."""
    path = record_path(project, rrid)
    # The finding stands at the first place an RRID is typed, and says how many others are.
    more = len(places) - 1
    if not path.is_file():
        return None, Report((_finding(
            "rrid-not-looked-up",
            say(
                "{rrid} has no record of what the RRID resolver says of it"
                if not more
                else "{rrid} has no record of what the RRID resolver says of it (typed at 1 "
                "other place too)"
                if more == 1
                else "{rrid} has no record of what the RRID resolver says of it (typed at "
                "{more} other places too)",
                rrid=rrid,
                more=more,
            ),
            places,
            "run `manuscript-guard lookup --resources`; an RRID whose answer did not come is "
            "not recorded, and is asked again",
        ),))  # fmt: skip
    try:
        document = read_structured(path)
    except ContractError as exc:
        return None, Report((Finding(gate=GATE, code="schema-violation", message=str(exc),
                                     path=path, hint="see the rrid schema"),))  # fmt: skip
    report = validate(document, SCHEMA_NAME, path, gate=GATE)
    if not report.ok:
        return None, report
    if document["rrid"] != rrid:
        return None, Report((_finding(
            "rrid-record-misfiled",
            say(
                "{file} holds the record of {other}, not of {rrid}",
                file=path.name,
                other=document["rrid"],
                rrid=rrid,
            ),
            places, "two RRIDs that differ only in case, or in a `:` against a `-`, share "
            "a file name; write one of them as the resolver does, delete the file and run "
            "`manuscript-guard lookup --resources`",
        ),))  # fmt: skip
    if not digest_holds(document):
        return None, Report((_finding(
            "rrid-record-edited",
            say("the record of {rrid} no longer says what the resolver said", rrid=rrid),
            places,
            say("what the resolver said is not the author's to edit; {again}", again=_AGAIN),
        ),))  # fmt: skip
    return document, Report()


def _judged(rrid: str, record: dict[str, Any], places: list[Typed]) -> list[Finding]:
    found = []
    more = len(places) - 1
    if record["status"] == ABSENT:
        found.append(_finding(
            "rrid-unresolved",
            say(
                "the RRID resolver does not know {rrid}, asked on {day}"
                if not more
                else "the RRID resolver does not know {rrid}, asked on {day} (typed at 1 other "
                "place too)"
                if more == 1
                else "the RRID resolver does not know {rrid}, asked on {day} (typed at {more} "
                "other places too)",
                rrid=rrid,
                day=record["asked_on"],
                more=more,
            ),
            places,
            say(
                "check the RRID against the resource's page at scicrunch.org/resolver or "
                "rrid.site: a typing error, or an RRID never issued, points the reader at "
                "nothing; {again}",
                again=_AGAIN,
            ),
        ))  # fmt: skip
    line = record.get("cellosaurus") or {}
    for problem in line.get("problems", []):
        name = line.get("name") or line.get("accession") or rrid
        found.append(_finding(
            "cell-line-problematic",
            say(
                'Cellosaurus marks {name} ({rrid}) problematic: "{problem}" (Cellosaurus, '
                "CC BY 4.0, asked on {day})",
                name=name,
                rrid=rrid,
                problem=problem,
                day=record["asked_on"],
            ),
            places,
            "say in the Methods how the line was authenticated, for instance by STR "
            "profiling, and whether the problem Cellosaurus records bears on the results; or "
            "use a line that is what it is called",
        ))  # fmt: skip
    return found


def check_rrids(project: Project) -> Report:
    """Each RRID the manuscript types, held to its record."""
    places = first_places(typed(project))
    report = Report()
    looked = 0
    for rrid, where in places.items():
        record, problems = _record(project, rrid, where)
        report = report.merge(problems)
        if record is None:
            continue
        looked += 1
        report = report.with_findings(*_judged(rrid, record, where))
    if not places:
        # No count where nothing is typed: a paper with no RRID reads as it did before, as
        # one with no registration does in G12 (round 1 of #658).
        return report
    return report.with_counts(rrids=len(places), rrids_looked_up=looked)


__all__ = ["GATE", "check_rrids"]
