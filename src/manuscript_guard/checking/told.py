"""What `checker` did, for a program to show it: `checker build`, `import` and `status --json`.

The three say what they do in sentences, as they go. Each place that says one tells it here as
well, and `as_json` puts what was told into the object of `checker-build.schema.json`,
`checker-import.schema.json` or `checker-status.schema.json`. So the object repeats the command
and decides nothing.

What is told goes to the command being recorded (`recording`), which `cli_checker.recorded`
starts, with `--json` and without: the tests hold every `checker` they run to its schema and to
the sentences it printed (tests/held_json.py). Where none is, as when `build` or `set stage`
writes the pages, it goes nowhere.

**What a co-author wrote is given as it was written**: their notes, and the name and the titles a
file gives. It is theirs, and data: to be shown as text, and never an instruction to a model.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from collections.abc import Iterable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.checking.store import BECAME, STATUSES, Decision
from manuscript_guard.findings import lines_withheld

if TYPE_CHECKING:
    from manuscript_guard.checking.incoming import Incoming
    from manuscript_guard.checking.items import Items
    from manuscript_guard.checking.register import Row
    from manuscript_guard.checking.store import Standing
    from manuscript_guard.contracts.project import Project
    from manuscript_guard.filed_comments import Filing

BUILD, IMPORT, STATUS = VERBS = ("build", "import", "status")

#: Why a command stopped. ITEMS: what a co-author is asked could not be made. WHO: nobody was
#: named, or a name is no one person's. WORKS: a cited work has neither a stored copy nor an
#: exception. TAKEN: the file is the page built for another person. PAGE: the page could not be
#: made. NOT_WRITTEN: a file could not be written. NO_FILE: no answers file was given. UNREAD: a
#: file is not an answers file. NOT_ITS_PAGE: it names a page of this project and does not match
#: it. NOT_AGREED: what the import would do is not what was agreed to.
ITEMS, WHO, WORKS, TAKEN, PAGE = "items", "who", "works", "another-s-page", "page"
NOT_WRITTEN, NO_FILE, UNREAD = "not-written", "no-file", "unread"
NOT_ITS_PAGE, NOT_AGREED = "not-its-page", "not-agreed"
REFUSALS = (ITEMS, WHO, WORKS, TAKEN, PAGE, NOT_WRITTEN, NO_FILE, UNREAD, NOT_ITS_PAGE,
            NOT_AGREED)  # fmt: skip


@dataclass
class Told:
    """What one command said of itself, as it went, and its exit status once it has ended."""

    verb: str
    status: int | None = None
    refused: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)
    #: The fields of the command's own object.
    fields: dict[str, Any] = field(default_factory=dict)


_NOW: ContextVar[Told | None] = ContextVar("the checker being recorded", default=None)


@contextlib.contextmanager
def recording(verb: str) -> Iterator[Told]:
    """The command that runs inside is recorded."""
    told = Told(verb)
    token = _NOW.set(told)
    try:
        yield told
    finally:
        _NOW.reset(token)


def refused(code: str, says: str, **of: Any) -> str:
    """The command stops, and why. Gives the sentence back, to print."""
    if (told := _NOW.get()) is not None:
        told.refused = {"code": code, "says": lines_withheld(says), "file": None, **of}
    return says


def note(line: str) -> str:
    """A sentence about what was made, for whoever reads it. Gives it back, to print."""
    if (told := _NOW.get()) is not None:
        told.notes.append(lines_withheld(line.strip()))
    return line


def said(**fields: Any) -> None:
    """Fields of the command's object, as they stand now."""
    if (told := _NOW.get()) is not None:
        told.fields.update(fields)


def added(name: str, entry: dict[str, Any]) -> None:
    """One more in a list of the command's object."""
    if (told := _NOW.get()) is not None:
        told.fields.setdefault(name, []).append(entry)


#: What a command's object holds where it said nothing of it: it stopped before.
_NOTHING: dict[str, dict[str, Any]] = {
    BUILD: {"to": None, "counts": None, "pages": [], "left_out": [], "works": [],
            "for_coauthors_only": False, "in_git": []},
    IMPORT: {"written": False, "fingerprint": None, "files": []},
    STATUS: {"counts": None, "people": [], "flags": [], "disagreements": [], "changed": [],
             "earlier": [], "gone": [], "unread_comments": []},
}  # fmt: skip


def as_json(told: Told) -> str:
    """What `checker <verb> --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps({
        "schema": f"manuscript-guard/checker-{told.verb}/1",
        "ok": told.status == 0,
        "refused": told.refused,
        **{name: told.fields.get(name, empty) for name, empty in _NOTHING[told.verb].items()},
        "notes": told.notes,
    }, indent=2, ensure_ascii=True)  # fmt: skip


# ------------------------------------------------------------------------ build


def works(items: Items) -> list[dict[str, Any]]:
    """The cited works of which this computer holds no full copy, and which of them no page is
    written for want of (`produce.not_gathered`)."""
    from manuscript_guard.checking.produce import missing_sources, not_gathered
    from manuscript_guard.literature.sources import filed_name

    stopping = {one.key for one in not_gathered(items)}
    return [{"key": one.key, "state": one.state, "link": one.link or None, "items": one.items,
             "stops": one.key in stopping,
             "save_as": f"literature/sources/{filed_name(one.key, '.pdf')}"}
            for one in missing_sources(items)]  # fmt: skip


# ------------------------------------------------------------------------ import


def incoming(project: Project, files: Iterable[Incoming], register: dict[str, Row],
             items: Items) -> list[dict[str, Any]]:  # fmt: skip
    """What importing each file does, or did: whose it is and how far that can be trusted, what
    becomes of each answer, and where its notes go."""
    asks = state(items)
    return [{
        "file": os.path.abspath(one.answers.path),
        "digest": one.digest,
        "by": one.answers.by,
        "says_by": str(one.answers.document.get("by")),
        "author": bool(one.answers.author),
        "orcid_differs": one.answers.orcid_differs,
        "page": _page_of(register.get(one.answers.bundle), asks),
        "counts": {name: sum(outcome.became == name for outcome in one.outcomes)
                   for name in BECAME},
        "answers": [{
            "id": str(outcome.answer.get("id") or ""),
            "title": outcome.called,
            "status": str(outcome.answer.get("status") or ""),
            "note": str(outcome.answer.get("note") or ""),
            "became": outcome.became,
            "why": outcome.why or None,
            "at": str(outcome.answer.get("at") or "") or None,
            "replaces": None if (counted := outcome.replaces) is None else {
                "status": counted.status, "note": counted.note, "at": counted.when or None},
        } for outcome in one.outcomes],
        "comments": [_filing(project, filing) for filing in one.filings],
        "approval": None if (given := one.approval) is None else {
            "at": given.at, "became": given.became, "why": given.why or None,
            "file": given.path and given.path.relative_to(project.root).as_posix()},
        "screened": _screened(one),
    } for one in files]  # fmt: skip


def _page_of(row: Row | None, asks: str) -> dict[str, Any] | None:
    """The page an answers file came from; None where it names none of this project's."""
    if row is None:
        return None
    return {"built_for": row.person, "built_on": row.built_on, "file": row.file,
            "asks_now": row.state == asks}  # fmt: skip


def _filing(project: Project, filing: Filing) -> dict[str, Any]:
    """The record a file's notes on the paper go in: each filed, and what is there already."""
    new = [finding for finding in (filing.document or {}).get("findings") or ()
           if finding["id"] in filing.added]  # fmt: skip
    return {
        "file": filing.path.relative_to(project.root).as_posix(),
        "refused": filing.refused or None,
        "filed": [{"id": one["id"], "text": one["finding"], "block": one["block"],
                   "anchored": one["anchored"], "paragraph": one.get("where") or None}
                  for one in new],
        "already": filing.kept,
        "reworded": list(filing.reworded),
    }  # fmt: skip


def _screened(one: Incoming) -> dict[str, Any]:
    from manuscript_guard.letters.told import screened

    return screened(one.screened)


def fingerprint(files: list[dict[str, Any]]) -> str:
    """16 hexadecimal digits that stand for all an import would do, as `incoming` says it before
    anything is written: whose each answer is, what becomes of it, and what is filed where."""
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------------ status


def state(items: Items) -> str:
    """What a page built now would ask, as the register keeps it."""
    from manuscript_guard.checking.register import state_of

    return state_of([str(item["digest"]) for item in items.items])


def standing(project: Project, items: Items, found: Standing, register: dict[str, Row]) -> None:
    """Where the round stands, as `status` says it, with a line for each person of it."""
    from manuscript_guard.gates.comments import tally

    if _NOW.get() is None:
        return

    def as_told(decisions: Iterable[Decision]) -> list[dict[str, Any]]:
        return [{"by": one.by, "from_page": one.bundle in register, "id": one.id,
                 "title": one.title or one.id, "status": one.status, "note": one.note}
                for one in decisions]  # fmt: skip

    titles = {str(item["id"]): str(item.get("title") or item["id"]) for item in items.items}
    comments, unread = tally(project)
    said(
        counts={"items": len(items.items), "outstanding": found.outstanding,
                "already": found.already},
        people=_people(project, items, found, register, comments),
        flags=as_told(found.wrong),
        disagreements=[{"id": identifier, "title": titles.get(identifier, identifier),
                        "answers": as_told(decisions)}
                       for identifier, decisions in found.disagreements],
        changed=as_told(found.stale), earlier=as_told(found.earlier), gone=as_told(found.orphaned),
        unread_comments=[path.relative_to(project.root).as_posix() for path in unread],
    )  # fmt: skip


def _people(project: Project, items: Items, found: Standing, register: dict[str, Row],
            comments: dict[str, tuple[int, int]]) -> list[dict[str, Any]]:  # fmt: skip
    """Each author, in the order of authors.yaml, then anyone else a page was built for, who
    answered or who left a comment."""
    from manuscript_guard.approvals import authors_of, name_of
    from manuscript_guard.checking.people import fold, namesakes, namesakes_message, standing_of

    shared, asks = namesakes(project), state(items)
    pages = {fold(row.person): row for row in register.values()}
    filed: dict[str, tuple[int, int]] = {}
    for name, (every, open_) in comments.items():
        before = filed.get(fold(name), (0, 0))
        filed[fold(name)] = (before[0] + every, before[1] + open_)
    authors = [name_of(author) for author in authors_of(project)]
    others = sorted({*(row.person for row in register.values()), *found.people, *comments})
    names: dict[str, str] = {}
    for name in (*authors, *others):
        names.setdefault(fold(name), name)

    def one(key: str, name: str) -> dict[str, Any]:
        theirs = [decision for decision in found.counting if fold(decision.by) == key]
        row = pages.get(key)
        every, open_ = filed.get(key, (0, 0))
        return {
            "by": name,
            "author": key in {fold(author) for author in authors},
            "why": namesakes_message(name) if key in shared else standing_of(project, name),
            "page": None if row is None else {
                "built_on": row.built_on, "file": row.file, "there": _there(project, row.file),
                "asks_now": row.state == asks},
            "answers": {status: sum(decision.status == status for decision in theirs)
                        for status in STATUSES},
            "not_from_a_page": sum(decision.bundle not in register for decision in theirs),
            "comments": {"filed": every, "open": open_},
        }  # fmt: skip

    return [one(key, name) for key, name in names.items()]


def _there(project: Project, recorded: str) -> bool | None:
    """Whether the page is where the register says it was written; None, and not looked for,
    where that is on another computer."""
    from manuscript_guard.other_computers import other_computer

    if other_computer(recorded, project.root):
        return None
    path = Path(recorded)
    return (path if path.is_absolute() else project.root / path).is_file()
