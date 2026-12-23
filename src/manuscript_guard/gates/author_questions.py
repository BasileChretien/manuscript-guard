"""G4: the questions to the authors that authors.yaml leaves open (`author_questions.py`).

`author-question-open`, one for each question, with its exact words: a note at the design and
analysis stages, a warning while the paper is drafted and a failure from internal review on
(Basile, 2026-11-26), as the statements the answers are for (`gates/statements.py`). The two the
manuscript answers, the ethics statement and the Data availability statement, are said by
`declaration-missing` there where the manuscript has none, on the same ladder, and not twice; here,
where all it has is a heading over nothing or over a placeholder (round 1 of #902: such a heading
silenced the question).
"""

from __future__ import annotations

from manuscript_guard.author_questions import (
    ETHICS,
    STATED,
    Open,
    ethics_recorded,
    open_in_record,
    table,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates.statements import severity_at, unanswered
from manuscript_guard.said import say

GATE = "G4"
OPEN = "author-question-open"
#: How many authors a finding names.
_NAMED = 5


def _asked(found: Open) -> str:
    """The question in its exact words, with the authors it is still open for."""
    if not found.of:
        return found.question.ask
    return say("{question} (not given for {authors} and {more} more)"
               if len(found.of) > _NAMED else "{question} (not given for {authors})",
               question=found.question.ask, authors=list(found.of[:_NAMED]),
               more=len(found.of) - _NAMED)  # fmt: skip


def _open(project: Project) -> list[Open]:
    """The questions open in authors.yaml, and those the manuscript has a heading for and no
    answer: an ethics approval on record is an answer, and only the statement is to be written."""
    found = open_in_record(project.authors)
    held = {one.question.id for one in found}
    kinds = unanswered(project)
    found += [Open(table()[id_]) for id_, kind in STATED.items()
              if kind in kinds and id_ not in held
              and not (id_ == ETHICS and ethics_recorded(project.authors))]  # fmt: skip
    return found


def check_author_questions(project: Project, stage: str | None = None) -> Report:
    severity = severity_at(stage)
    return Report(tuple(
        Finding(
            gate=GATE, code=OPEN, severity=severity, path=project.root / "authors.yaml",
            message=_asked(found),
            hint=say("ask the authors, in these words, and never fill it from a guess or from "
                     "their other papers: {why} The answer goes in {field}",
                     why=found.question.why, field=found.question.answered_in),
            subject=found.question.id,
        )
        for found in _open(project)
    ))  # fmt: skip
