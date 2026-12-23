"""G7: the searches a paper rests on are on file as they were run.

`literature/searches.yaml` lists them, and `record search` files each run with what it brought
(`literature/searches.py`). This holds what is on file to itself; whether a search was a good
one is a librarian's to say:

- `search-record-edited`: a run, or its rows, changed since it was sealed, copied under another
  name, or one of the two gone. It fails from drafting: what a database gave on a day is not
  the author's to edit.
- `search-count-mismatch`: the source showed another number of records than its files hold, and
  the person who ran the search does not say why. `record search` refuses such a run, so this
  is of a record written any other way. A note before drafting, a warning from it, and a failure
  at submission.

A run of a search the list no longer has puts the list out of shape (G0). The topics are held to
the strategies in `gates/topics.py`. A paper that keeps no searches is asked for nothing.
"""

from __future__ import annotations

from collections.abc import Iterator

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.literature.searches import (
    SEARCHES_FILE,
    Run,
    explained,
    read_runs,
    read_searches,
    searches_path,
)
from manuscript_guard.policy import DRAFTING, SUBMISSION, stage_index
from manuscript_guard.said import say

GATE = "G7"


def check_searches(project: Project, stage: str) -> Report:
    """Each run on file held to its seal, its rows and the count its source showed."""
    listed, report = read_searches(project)
    runs = read_runs(project)
    if listed is None and not runs:
        return report
    found = [finding for run in runs for finding in _of(run, stage)]
    if report.ok:
        known = {one.id for one in listed or ()}
        found += [_unlisted(project, run) for run in runs
                  if run.record is not None and run.record["search"] not in known]  # fmt: skip
    sound = [run.record for run in runs if run.record is not None and run.problem is None]
    return report.with_findings(*found).with_counts(
        searches=len(listed or ()), search_runs=len(sound),
        search_records=sum(record["records_read"] for record in sound),
    )  # fmt: skip


def _of(run: Run, stage: str) -> Iterator[Finding]:
    if run.problem is not None:
        yield Finding(
            gate=GATE, code="search-record-edited", severity=FAIL, path=run.path,
            subject=run.path.stem,
            message=say("{file} is not as `record search` wrote it: {problem}",
                        file=run.path.name, problem=run.problem),
            hint="take the run and its rows back as they were filed, from git or a copy; a "
            "spreadsheet that opens the rows and saves them may change them. A search run again "
            "is recorded as a further run",
        )  # fmt: skip
        return
    record = run.record
    if record is None or explained(record):
        return
    if stage == SUBMISSION:
        severity = FAIL
    else:
        severity = WARN if stage_index(stage) >= stage_index(DRAFTING) else INFO
    yield Finding(
        gate=GATE, code="search-count-mismatch", severity=severity, path=run.path,
        subject=run.path.stem,
        message=say("{source} showed {shown} record for the search {run}, its files hold {read}, "
                    "and the person who ran it does not say why" if record["records"] == 1 else
                    "{source} showed {shown} records for the search {run}, its files hold {read}, "
                    "and the person who ran it does not say why",
                    source=record["source"], shown=record["records"], run=run.path.stem,
                    read=record["records_read"]),
        hint="export what is missing and record the search again with every file, or with --why "
        "where the files are whole",
    )  # fmt: skip


def _unlisted(project: Project, run: Run) -> Finding:
    return Finding(
        gate="G0", code="schema-violation", path=searches_path(project),
        message=say("searches: {file} is a run of {search}, which literature/{list} does not have",
                    file=run.path.name, search=run.search, list=SEARCHES_FILE),
        hint="put the search back on the list: what its runs brought is part of what was found",
    )  # fmt: skip


__all__ = ["check_searches"]
