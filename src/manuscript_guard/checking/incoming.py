"""The answers files of one import: read, planned together, then written.

`checker import` says and does what `plan` gives, and `checker import --dry-run` says it alone.
So what a person is shown of a co-author's file is what its import would record, and not a
second reading of it.

The files are planned one after another, each on what the ones before it would record: two files
of one person record an answer once, as they do imported one at a time.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.checking import approving, notes, store
from manuscript_guard.checking.answers import Answers
from manuscript_guard.checking.approving import Approval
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
    #: What becomes of the approval of the paper it holds; None where it holds none.
    approval: Approval | None = None

    def became(self, what: str) -> list[Outcome]:
        return [outcome for outcome in self.outcomes if outcome.became == what]

    @property
    def troubled(self) -> bool:
        """Whether something in it is not recorded, or counts for nothing."""
        return (any(outcome.became not in (store.COUNTS, store.ALREADY)
                    for outcome in self.outcomes)
                or any(filing.refused for filing in self.filings)
                or (self.approval is not None
                    and self.approval.became in (approving.EARLIER, approving.NOT_RECORDED))
                )  # fmt: skip

    @property
    def counts(self) -> bool:
        """Whether something in it is recorded, and counts."""
        return (bool(self.became(store.COUNTS)) or any(filing.added for filing in self.filings)
                or (self.approval is not None
                    and self.approval.became == approving.APPROVES))  # fmt: skip


def plan(project: Project, items: Items,
         files: Iterable[tuple[Answers, Reading]]) -> tuple[Incoming, ...]:  # fmt: skip
    """What importing `files`, each with what it hides, does, in this order. Nothing is
    written."""
    out: list[Incoming] = []
    before: list[Outcome] = []
    records: dict[Path, dict] = {}
    approved: dict[Path, dict] = {}
    for answers, screened in files:
        digest = hashlib.sha256(answers.path.read_bytes()).hexdigest()
        outcomes = store.plan(project.root, answers, items, before)
        filings = [_as_written(one) for one in notes.plan(project, answers, pending=records)]
        before += outcomes
        records |= {one.path: one.document for one in filings if one.document is not None}
        approval = _approval(project, answers, digest, approved)
        if approval is not None and approval.record is not None:
            approved[approval.path] = approval.record
        out.append(Incoming(answers, digest, screened, outcomes, tuple(filings), approval))
    return tuple(out)


def _approval(project: Project, answers: Answers, digest: str,
              pending: dict[Path, dict]) -> Approval | None:  # fmt: skip
    from manuscript_guard.approvals import version_of

    if not answers.document.get("approves"):
        return None
    return approving.plan(project, answers, digest, version_of(project), pending)


def _as_written(filing: Filing) -> Filing:
    """The filing, or, where the record it holds is none that can be written, why."""
    try:
        if filing.document is not None:
            written(filing)
    except FilingError as exc:
        return Filing(filing.path, filing.commenter, refused=str(exc))
    return filing


def write(project: Project, files: Iterable[Incoming]) -> Iterator[Incoming]:
    """Record the files of one import in their order, each as it was planned. Gives each back as
    it was written, once it is: a record of notes that could not be is refused, with why."""
    unfiled: dict[Path, str] = {}
    unwritten: set[Path] = set()
    for one in files:
        store.write(project.root, one.outcomes)
        filings = [_written(filing) for filing in _left(project, one, unfiled)]
        unfiled |= {filing.path: filing.refused for filing in filings if filing.refused}
        approval = one.approval
        if approval is not None and approval.path in unwritten:
            # Planned on one that a file before it was to write, and could not.
            approval = _approval(project, one.answers, one.digest, {})
        written_one = approving.write(approval) if approval is not None else None
        if written_one is not approval:
            unwritten.add(approval.path)
        yield replace(one, filings=tuple(filings), approval=written_one)


def recorded(files: Iterable[Incoming]) -> bool:
    """Whether what files that were written hold is in the record: something of it was put there,
    or there was nothing that could not be. Not where all that was new was refused."""
    made = list(files)
    return any(_added(one) for one in made) or not any(_lost(one) for one in made)


def _added(one: Incoming) -> bool:
    return (bool(store.rows_of(one.outcomes)) or any(filing.added for filing in one.filings)
            or (one.approval is not None and one.approval.record is not None))  # fmt: skip


def _lost(one: Incoming) -> bool:
    return (bool(one.became(store.NOT_RECORDED)) or any(filing.refused for filing in one.filings)
            or (one.approval is not None
                and one.approval.became == approving.NOT_RECORDED))  # fmt: skip


def _written(filing: Filing) -> Filing:
    try:
        write_filing(filing)
    except (FilingError, OSError) as exc:
        return Filing(filing.path, filing.commenter, refused=str(exc))
    return filing


def _left(project: Project, one: Incoming, unfiled: dict[Path, str]) -> Iterable[Filing]:
    """What is left to file of a file's notes, where the records in `unfiled` could not be
    written for one before it. It was planned on what that one would have written there. So a
    note such a record held before is there already, and any other is filed nowhere."""
    if unfiled.keys().isdisjoint(filing.path for filing in one.filings):
        return one.filings
    return [Filing(filing.path, filing.commenter, refused=unfiled[filing.path])
            if filing.document is not None and filing.path in unfiled else filing
            for filing in notes.plan(project, one.answers)]  # fmt: skip
