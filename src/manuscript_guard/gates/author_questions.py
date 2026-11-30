"""G4: the questions to the authors that authors.yaml leaves open (`author_questions.py`).

`author-question-open`, one for each question, with its exact words: a note at the design and
analysis stages, a warning while the paper is drafted and a failure from internal review on
(Basile, 2026-11-26), as the statements the answers are for (`gates/statements.py`). The two the
manuscript answers, the ethics statement and the Data availability statement, are said by
`declaration-missing` there, on the same ladder, and not twice.
"""

from __future__ import annotations

from manuscript_guard.author_questions import Open, open_in_record
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates.statements import severity_at

GATE = "G4"
OPEN = "author-question-open"
#: How many authors a finding names.
_NAMED = 5


def _of(found: Open) -> str:
    if not found.of:
        return ""
    more = f" and {len(found.of) - _NAMED} more" if len(found.of) > _NAMED else ""
    return f" (not given for {', '.join(found.of[:_NAMED])}{more})"


def check_author_questions(project: Project, stage: str | None = None) -> Report:
    severity = severity_at(stage)
    return Report(tuple(
        Finding(
            gate=GATE, code=OPEN, severity=severity, path=project.root / "authors.yaml",
            message=f"{found.question.ask}{_of(found)}",
            hint=f"ask the authors, in these words, and never fill it from a guess or from their "
            f"other papers: {found.question.why} The answer goes in {found.question.answered_in}",
            subject=found.question.id,
        )
        for found in open_in_record(project.authors)
    ))  # fmt: skip
