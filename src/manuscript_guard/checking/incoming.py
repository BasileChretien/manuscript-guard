"""The answers files of one import: read, planned together, then written.

`checker import` says and does what `plan` gives, and `checker import --dry-run` says it alone.
So what a person is shown of a co-author's file is what its import would record, and not a
second reading of it.

The files are planned one after another, each on what the ones before it would record: two files
of one person record an answer once, as they do imported one at a time.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.checking import notes, store
from manuscript_guard.checking.answers import Answers
from manuscript_guard.checking.items import Items
from manuscript_guard.checking.store import Outcome
from manuscript_guard.contracts.project import Project
from manuscript_guard.filed_comments import Filing, FilingError, write_filing, written
from manuscript_guard.hidden.word import Reading


@dataclass(frozen=True)
class Incoming:
    """One answers file, and what importing it does."""

    answers: Answers
    #: The SHA-256 of the file.
    digest: str
    #: What the file holds that its reader does not see.
    screened: Reading
    outcomes: tuple[Outcome, ...]
    #: Where the notes it holds on the paper are filed.
    filings: tuple[Filing, ...]

    def became(self, what: str) -> list[Outcome]:
        return [outcome for outcome in self.outcomes if outcome.became == what]

    @property
    def troubled(self) -> bool:
        """Whether something in it is not recorded, or counts for nothing."""
        return (any(outcome.became not in (store.COUNTS, store.ALREADY)
                    for outcome in self.outcomes)
                or any(filing.refused for filing in self.filings))  # fmt: skip


def plan(project: Project, items: Items,
         files: Iterable[tuple[Answers, Reading]]) -> tuple[Incoming, ...]:  # fmt: skip
    """What importing `files`, each with what it hides, does, in this order. Nothing is
    written."""
    out: list[Incoming] = []
    rows: list[store.Decision] = []
    records: dict[Path, dict] = {}
    for answers, screened in files:
        outcomes = store.plan(project.root, answers, items, rows)
        filings = [_as_written(one) for one in notes.plan(project, answers, pending=records)]
        rows += store.rows_of(outcomes)
        records |= {one.path: one.document for one in filings if one.document is not None}
        out.append(Incoming(answers, hashlib.sha256(answers.path.read_bytes()).hexdigest(),
                            screened, outcomes, tuple(filings)))  # fmt: skip
    return tuple(out)


def _as_written(filing: Filing) -> Filing:
    """The filing, or, where the record it holds is none that can be written, why."""
    try:
        if filing.document is not None:
            written(filing)
    except FilingError as exc:
        return Filing(filing.path, filing.commenter, refused=str(exc))
    return filing


def write(project: Project, one: Incoming) -> Incoming:
    """Record one file as it was planned. Gives it back as it was written: a record of notes
    that could not be is refused, with why."""
    store.write(project.root, one.outcomes)
    filings = []
    for filing in one.filings:
        try:
            write_filing(filing)
        except (FilingError, OSError) as exc:
            filing = Filing(filing.path, filing.commenter, refused=str(exc))
        filings.append(filing)
    return replace(one, filings=tuple(filings))
