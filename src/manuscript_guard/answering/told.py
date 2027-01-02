"""Where the revision rounds stand, for a program to read: `respond --json`.

G13 and G2's reading of the replies decide; this puts what they found beside the round, the
point and the claim each finding is about, which a finding of `check --json` says in its
sentence alone. `respond.schema.json` describes it.

A finding is the one `check` gives at the paper's stage, or at a submission: before one, G13
warns of what it will then stop, a number typed in a reply is not yet due, and a value of a
reply that does not exist is told until the draft, and fails from then on. A note that is no
round fails at every stage (`policy.py`).

A point is `unanswered` with no response, `refused` where something found of it fails at
submission, and `answered` otherwise, whatever the stage. A claim nobody can check, in a round
that keeps no copy of what was sent, does not refuse the point, as it does not block (G13).
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from manuscript_guard.build_told import Kept, kept_as_json
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, WARN, Finding, Report, lines_withheld
from manuscript_guard.gates.numbers_replies import reply_reader
from manuscript_guard.gates.revision import GATE, PointRead, RoundRead, read_rounds
from manuscript_guard.gates.revision import rounds as rounds_of
from manuscript_guard.policy import SUBMISSION, apply_stage, resolve_stage
from manuscript_guard.text_files import held_bytes

SCHEMA = "manuscript-guard/respond/1"
UNANSWERED, ANSWERED, REFUSED = "unanswered", "answered", "refused"
STATES = (UNANSWERED, ANSWERED, REFUSED)
#: What a round says of itself, each as the note gives it or null.
_HEAD = ("journal", "editor", "decision", "received_on")
_CLAIM = ("kind", "name", "quote", "section", "note")


@dataclass(frozen=True)
class Letter:
    """What became of the Word letter of `respond --word`: `why` it was not written, or what makes
    the one that was a `draft`; the works its answers cite that the library lacks; the copies made
    of a letter somebody had changed; and what was found of it."""

    path: Path
    why: str | None = None
    draft: str | None = None
    unknown: tuple[str, ...] = ()
    kept: tuple[Kept, ...] = ()
    report: Report = field(default_factory=Report)

    @property
    def ok(self) -> bool:
        return self.why is None and self.report.ok

    def as_json(self) -> dict[str, Any]:
        return {
            "path": os.path.abspath(self.path),
            "written": self.why is None,
            "why": None if self.why is None else lines_withheld(self.why.strip()),
            "draft": self.draft,
            "unknown": list(self.unknown),
            "kept": [kept_as_json(one) for one in self.kept],
            "findings": list(_said(list(self.report.findings))),
        }


def document(project: Project, *, submission: bool, status: int | None = None,
             letter: Letter | None = None) -> dict[str, Any]:  # fmt: skip
    """The rounds as `respond --json` says them. `status` is the exit status of the command,
    where it did more than read; read alone, it is 1 where `check` fails on a round, at this
    stage, or with no round. `submission` holds the rounds to one, whatever the paper's stage. A
    round whose own files cannot be read is told as not readable, beside the others."""
    numbers = reply_reader(project)
    # Before the notes are read: of a file changed since, the digest is not the one it has.
    digests = {path: _digest(path) for _number, path in rounds_of(project)}
    # Read as at submission, which says which findings refuse a point; shown as asked.
    read = [(one, [replace(point, written=point.written.merge(numbers(one, point)))
                   for point in one.points])
            for one in read_rounds(project, FAIL, each=True)]  # fmt: skip
    found = [finding for one, points in read
             for report in (one.report, *(point.report for point in points))
             for finding in report.findings]  # fmt: skip
    stage = resolve_stage(project, None, submission)
    at_submission = stage == SUBMISSION
    if not at_submission:
        eased = [_before_submission(finding, one) for one, points in read
                 for report in (one.report, *(point.report for point in points))
                 for finding in report.findings]  # fmt: skip
        held, _deferred = apply_stage(Report(findings=tuple(eased)), stage)
        shown = list(held.findings)
    else:
        shown = found
    said = _said(shown)
    rounds = [_round(project, one, digests.get(one.path), points, said)
              for one, points in read]  # fmt: skip
    states = [point["state"] for one in rounds for by in one["reviewers"] for point in by["points"]]
    failing = any(finding.severity == FAIL for finding in found)
    if status is None:
        status = int(not read or any(finding.severity == FAIL for finding in shown))
    return {
        "schema": SCHEMA,
        "ok": status == 0,
        "submission": at_submission,
        "complete": bool(states) and not failing,
        "counts": {"rounds": len(read), "points": len(states),
                   **{state: states.count(state) for state in STATES}},
        "rounds": rounds,
        **({} if letter is None else {"letter": letter.as_json()}),
    }  # fmt: skip


def as_json(said: dict[str, Any]) -> str:
    """What `respond --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(said, indent=2, ensure_ascii=True)


def _digest(path: Path) -> str | None:
    """The digest of a note, None where it cannot be read, which `read_rounds` then says."""
    try:
        return hashlib.sha256(held_bytes(path)).hexdigest()
    except OSError:
        return None


def _before_submission(finding: Finding, read: RoundRead) -> Finding:
    """A finding read as at submission, as G13 gives it before one: a warning, but where the
    note is no round or cannot be read (`read.document`). The stage says what becomes of any other
    failure."""
    held_back = finding.gate == GATE and read.document is not None and finding.severity == FAIL
    return replace(finding, severity=WARN) if held_back else finding


def _said(findings: list[Finding]) -> Iterator[dict[str, Any]]:
    """Each finding as `check --json` gives it, in the order given: taken one after another by
    what holds them, so that two of one key keep the ordinals of the whole run."""
    from manuscript_guard import columns
    from manuscript_guard.keys import keyed_json

    return iter(keyed_json([one.keyed() for one in findings],
                           columns.as_json(findings, columns.on_disk)))  # fmt: skip


def _taken(report: Report, said: Iterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [next(said) for _finding in report.findings]


def _round(
    project: Project, read: RoundRead, digest: str | None, points: Iterable[PointRead],
    said: Iterator[dict[str, Any]],
) -> dict[str, Any]:  # fmt: skip
    from manuscript_guard.markedup.rounds import sent_copy
    from manuscript_guard.sent_copy import folder_of, keeps_text, opened_from

    held = read.document or read.note or {}
    folder = folder_of(project, read.number)
    paper = sent_copy(project, read.number)
    own = _taken(read.report, said)
    by: dict[str, list[dict[str, Any]]] = {}
    for point in points:
        by.setdefault(point.reviewer, []).append(_point(point, said))
    return {
        "round": read.number,
        "file": read.path.relative_to(project.root).as_posix(),
        "digest": digest,
        "readable": read.document is not None,
        **{name: held.get(name) for name in _HEAD},
        "sent": {
            "folder": folder.relative_to(project.root).as_posix(),
            "kept": bool(held) and keeps_text(project, read.number, held),
            "document": None if paper is None else paper.relative_to(project.root).as_posix(),
            "files": [one["file"] for one in opened_from(held)],
        },
        "reviewers": [{"id": name, "points": listed} for name, listed in by.items()],
        "findings": own,
    }


def _point(read: PointRead, said: Iterator[dict[str, Any]]) -> dict[str, Any]:
    point = read.point
    answer = _taken(read.answer, said)
    changed = point.get("changed") or []
    # A point with no answer has no claim read, and is given its claims all the same.
    reports = read.claims or tuple(Report() for _entry in changed)
    unsure = read.unsure or tuple(None for _entry in changed)
    claims = [{**{name: entry.get(name) for name in _CLAIM},
               "unsure": None if doubt is None else doubt.as_json(),
               "findings": _taken(report, said)}
              for entry, report, doubt in zip(changed, reports, unsure, strict=True)]  # fmt: skip
    response = str(point.get("response") or "")
    if not response.strip():
        state = UNANSWERED
    else:
        state = REFUSED if any(one.severity == FAIL for one in read.report.findings) else ANSWERED
    return {
        "id": point["id"],
        "state": state,
        "comment": point["comment"],
        "where": point.get("where"),
        "response": response,
        "rebutted": str(point.get("rebutted") or ""),
        "claims": claims,
        "findings": answer + _taken(read.written, said),
    }
