"""Where the covering letter stands, for a program to read: `covering-letter --json`.

The object repeats what the command says and decides nothing. What is found in the letter is what
`check` finds in it at submission, whatever the paper's stage: a gap in a letter just begun is what
its authors have still to write.
"""

from __future__ import annotations

import json
from typing import Any

from manuscript_guard.contracts.project import Project
from manuscript_guard.covering_letter import Letter
from manuscript_guard.findings import Report
from manuscript_guard.policy import SUBMISSION

SCHEMA = "manuscript-guard/covering-letter/1"
#: Why the command did not do what was asked: no letter is there to say anything of, one is there
#: already, or none can be begun.
ERRORS = ("none", "there", "no-journal", "no-file")


def document(
    project: Project, letter: Letter | None, report: Report, *, status: int, begun: bool = False,
    error: tuple[str, str] | None = None, unread: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    """The letter as `covering-letter --json` says it, once the command has ended. `unread` is why
    what is in a letter just begun was not looked at."""
    found = json.loads(report.to_json(stage=SUBMISSION))
    return {
        "schema": SCHEMA,
        "ok": status == 0,
        "letter": None if letter is None else {
            "file": letter.file(project), "exists": letter.path.is_file(), "begun": begun,
            "journal": letter.journal, "name": letter.name, "round": letter.round,
        },
        "asks": [{"rule": rule, "quote": quote} for rule, quote in (letter.asks if letter else ())],
        "error": None if error is None else {"code": error[0], "says": error[1]},
        "unread": unread,
        "findings": found["findings"],
    }  # fmt: skip


def as_json(said: dict[str, Any]) -> str:
    """What `covering-letter --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(said, indent=2, ensure_ascii=True)
