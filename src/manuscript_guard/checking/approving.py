"""A co-author's approval of the paper, given on their own checker page and brought in with their
answers.

DESIGN.md, "A co-author approves the paper on their page", has the reasons. The page of an author
that carries the paper shows under it what `submit` prints in the authors' names, which an approval
is of too (`approvals.Version`), and a button. The answers file then holds when they pressed it and
the two digests the page carried. So what they approved is what their page showed, whatever has
become of the paper since.

`checker import` holds the file to the page first (`answers._held_to`): the register keeps what an
approval given on each page is of, so a file edited to approve another version is refused whole.
What is left is planned here, with the rest of the import, and written as `approve` writes one, with
the page it came by:

* of the paper as it is: recorded, and `submit` counts it as any other;
* of a version that has changed since: recorded, and `submit` says that it is of an earlier one;
* one of theirs is on record and stands: of the same version, of the paper as it is, or, where both
  are of earlier versions, the one given last. Nothing is written;
* not recorded: the file comes from no page made here, so that the name in it is only what the file
  says (Basile, 2027-01-01), or the name is no author's, or the file that would hold the approval
  holds something else.

A co-author may approve with items unanswered or said to be wrong (Basile, 2027-01-01): the page
says how many first, and `submit` goes on saying what is open.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from manuscript_guard.approvals import (
    Version,
    authors_of,
    name_of,
    path_of,
    record_of,
    recorded_for,
    write_record,
)
from manuscript_guard.checking.answers import Answers
from manuscript_guard.contracts.project import Project

#: What becomes of an approval in an answers file.
APPROVES, EARLIER, ALREADY, STANDS, NOT_RECORDED = BECAME = (
    "approves", "earlier", "already", "stands", "not-recorded")  # fmt: skip


@dataclass(frozen=True)
class Approval:
    """What importing a file does with the approval in it."""

    #: When they gave it, as the page wrote it.
    at: str
    became: str
    #: Why nothing is written, or what is on record already.
    why: str = ""
    path: Path | None = None
    #: The record, where one is written.
    record: dict | None = None


def plan(project: Project, answers: Answers, digest: str, version: Version,
         pending: Mapping[Path, dict]) -> Approval | None:  # fmt: skip
    """What importing `answers`, a file whose SHA-256 is `digest`, does with the approval in it,
    the paper being `version`; None where it holds none. Nothing is written. `pending` are the
    approvals that the files before it in one import would write."""
    given = answers.document.get("approves")
    if not given:
        return None
    at = str(given["at"])
    if answers.claimed:
        return Approval(at, NOT_RECORDED, (
            f"the file comes from no page made here, so that {answers.by} gave it is only what the "
            "file says; send them a page made here (`checker build`), or once they have told you "
            "that they approve this version, `approve --as` records it"))  # fmt: skip
    author = next((one for one in authors_of(project) if name_of(one) == answers.by), None)
    if author is None:
        return Approval(at, NOT_RECORDED, f"{answers.by} is no author in authors.yaml now")
    path = path_of(project, author)
    held, trouble = (pending[path], "") if path in pending else recorded_for(project, author)
    if trouble:
        return Approval(at, NOT_RECORDED, f"{trouble}; put it right, then import again", path)
    document, front = str(given["document_sha256"]), str(given["front_sha256"])
    current = (document, front) == (version.document, version.front)
    if held is not None:
        on = str(held["approved_on"])
        if (held["document_sha256"], held.get("front_sha256")) == (document, front):
            return Approval(at, ALREADY, f"theirs of {on} is of this version", path)
        if not current and (why := _stands(held, at, version)):
            return Approval(at, STANDS, why, path)
    return Approval(at, APPROVES if current else EARLIER, path=path, record=record_of(
        author, document, front, at[:10],
        came_by={"page": answers.bundle, "answered_at": at, "file_sha256": digest}))  # fmt: skip


def _stands(held: Mapping, at: str, version: Version) -> str:
    """Why the approval on record stands, and one given at `at` of an earlier version does not take
    its place; "" where it does, being the later of two that are both of earlier versions."""
    on = str(held["approved_on"])
    if held["document_sha256"] == version.document and held.get("front_sha256") in (
            None, version.front):  # fmt: skip
        return f"theirs of {on} is of the paper as it is"
    if came_by := held.get("came_by"):
        later = datetime.fromisoformat(came_by["answered_at"]) >= datetime.fromisoformat(at)
    elif on == at[:10]:
        # `approve` keeps the day alone.
        return "theirs was given the same day, at an hour that is not on record"
    else:
        later = on > at[:10]
    return f"theirs of {on} was given later" if later else ""


def write(approval: Approval) -> Approval:
    """The approval written, or, where it could not be, said to be not recorded, with why."""
    if approval.record is None or approval.path is None:
        return approval
    try:
        write_record(approval.path, approval.record)
    except OSError as exc:
        return Approval(approval.at, NOT_RECORDED,
                        f"{approval.path.name} could not be written ({exc})", approval.path)
    return approval
