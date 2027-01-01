"""The changes the app's assistant proposes to the paper's text, from its asking to the file.

The model has one tool here, `propose_edit`, and it writes nothing. What it proposes is held in this
module with the text it was made on, and shown to the person. Taking one is a request of the window,
which no tool of the assistant's can make: whole, in part, or in the person's own words. It is then
checked once more as it would be (`changes.py`), so that a change is held to the rules whoever
worded it last.

**The record first, then the text.** A change that is taken is written in the conversation's record
(`ai_use_record`) with a mark, then in the text, held to the digest the window read it with
(`texts.py`), and then the mark comes off. Where the text cannot be written, the change is taken out
of the record again. An engine that is killed in between leaves the mark, and `unfinished` puts it
right when the paper is next opened, by what the file holds: the text with the change, and the mark
comes off; the text without it, and the change is taken out and proposed again; neither, and the
person is asked, since only they know what they did to the file since.

One change at a time is written or put right in a paper, whatever program does it (`hold.alone`):
a window that opens it while another writes would else take the mark for one left behind. A mark
that another computer made is left to it. A shared folder brings the record before the text.
"""

from __future__ import annotations

import contextlib
import json
import secrets
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard import ai_use_record, guard, hold
from manuscript_guard.ai_use_record import PURPOSES, AssistantRecordError, Change, Unfinished
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.findings import Report
from manuscript_guard.panel.assistant import agreement
from manuscript_guard.panel.assistant.shape import Tool
from manuscript_guard.serve import changes, jobs, texts
from manuscript_guard.serve.changes import MALFORMED, Edit, NotMade

#: The error of a change that was not made, or of a proposal that is not there to be answered. Its
#: data says why, by one of `changes`' codes or `GONE`, and what the comparison found.
NOT_TAKEN = -32005
GONE = "gone"
#: What `hold.alone` is asked for: to write a change with its record, or to put one right.
_WRITING = "change"
#: The characters of why it is proposed, and how many warnings of it the model is told.
_WHY, _TOLD = 2_000, 10

PROPOSE_EDIT = Tool(
    "propose_edit",
    "Proposes to the person that a passage of the paper's text be changed. It is in no file until "
    "they accept it, and they may accept a part of it or word it otherwise. Quote the passage to "
    "the letter as the file has it, and no more of it than changes. Other words for it, or a "
    "translation, keep each result, number, citation, code and address as it is written. A new "
    "sentence takes its results by their names between braces and its citations from the works in "
    "references.bib, and types no number.",
    {
        "type": "object",
        "properties": {
            "file": {"type": "string", "description": "The file, by its path from the paper's "
                     "folder, such as manuscript/main.md."},
            "passage": {"type": "string", "description": "The words to change, as they stand in "
                        "the file. They must be there once: quote a little more where they are "
                        "there twice."},
            "words": {"type": "string", "description": "What is to stand in their place."},
            "why": {"type": "string", "description": "Why, for the person, in a sentence or two."},
            "purpose": {"type": "string", "enum": list(PURPOSES), "description": "drafting: a new "
                        "sentence, or one that says something new. editing: the same thing in "
                        "other words. translation: the same thing in another language."},
        },
        "required": ["file", "passage", "words", "why", "purpose"],
        "additionalProperties": False,
    },
    # What is wrong with a change is said with the words of the text it would lose.
    gives=frozenset({agreement.PAPER}),
)  # fmt: skip


@dataclass(frozen=True)
class Proposal:
    """A change that waits for the person's answer. Its words are the paper's, and no log's."""

    id: str
    #: The paper's folder, and the file by the name `text/files` gives it.
    folder: Path
    file: str
    #: The SHA-256 of the file it was made on.
    digest: str
    section: str | None
    passage: str = field(repr=False)
    words: str = field(repr=False)
    #: What the model proposed. It is `words`, but for a change offered again (`unfinished`), which
    #: is in the words the person had accepted.
    proposed: str = field(repr=False)
    why: str | None = field(repr=False)
    purpose: str
    report: Report = field(repr=False)
    #: The record of the conversation it came from, and the model as the provider named it.
    record: Path
    answered: str | None

    def as_data(self) -> dict[str, Any]:
        """What the window shows of it."""
        cut = changes.parts(self.passage, self.words)
        return {
            "proposal": self.id, "file": self.file, "section": self.section,
            "digest": self.digest, "passage": self.passage, "words": self.words,
            "parts": [{"was": one.was, "now": one.now} for one in cut],
            "why": self.why, "purpose": self.purpose, "report": _as_data(self.report),
        }  # fmt: skip


    def taken(self, edit: Edit, text: str, digest: str) -> dict[str, Any]:
        """The change in the text, in the words of `edit`, and in the record it belongs to."""
        return _accepted(self, edit, text, digest)

    def refused(self, why: str | None, by: str | None) -> None:
        """The person does not want it. The record counts it, and has no place for its words, nor
        for a reason."""
        if why is not None or by is not None:
            raise JsonRpcInvalidParams("`why` and `by` are for a wording a reviewer asked for")
        try:
            ai_use_record.refused(self.record)
        except AssistantRecordError as error:
            raise _not_recorded(error) from None


@dataclass(frozen=True)
class Checked:
    """A change that may be made: the file it goes in, what that held, and what it is to hold."""

    asked: texts.Asked
    root: Path
    path: Path
    was: bytes = field(repr=False)
    made: changes.Made = field(repr=False)

    @property
    def new(self) -> bytes:
        return texts.as_saved(self.was, self.made.text)


def told_to_the_model(proposal: Proposal) -> str:
    """The tool's answer where the change may be proposed."""
    warned = [one.message for one in proposal.report.findings]
    more = f"\n- and {len(warned) - _TOLD} more" if len(warned) > _TOLD else ""
    return ("The person is shown this change, and is asked to accept it. It is in no file until "
            "they do.") + (
        "\nThey are warned with it that:" + "".join(f"\n- {one}" for one in warned[:_TOLD]) + more
        if warned else "")  # fmt: skip


def _as_data(report: Report | None) -> dict[str, Any] | None:
    return None if report is None else json.loads(report.to_json())


class Proposals:
    """The proposals nobody has answered yet, of every conversation of this engine."""

    def __init__(self) -> None:
        self.held: dict[str, Proposal] = {}

    # ----------------------------------------------------------------------- proposing

    def propose(self, folder: Path, given: Mapping[str, Any], *, record: Path,
                answered: str | None) -> Proposal:  # fmt: skip
        """Hold what a model gave `propose_edit` in the paper `folder` is in, for the person to
        answer. `NotMade` says to the model why it may not be."""
        asked = _asked(given)
        edit = Edit(asked["file"], asked["passage"], asked["words"], asked["purpose"])
        made = changes.told(folder, lambda: _proposal(
            folder, edit, proposed=edit.words, why=asked["why"], record=record,
            answered=answered))  # fmt: skip
        return self._hold(made)

    def _hold(self, proposal: Proposal) -> Proposal:
        self.held[proposal.id] = proposal
        return proposal

    def offer(self, folder: Path, kind: type[Proposal], found: Iterable[Proposal]) -> None:
        """Hold what was `found` in place of every proposal of this `kind` for the paper."""
        for name in [name for name, one in list(self.held.items())
                     if type(one) is kind and one.folder == folder]:  # fmt: skip
            self.held.pop(name, None)
        for one in found:
            self._hold(one)

    def forget(self, record: Path) -> None:
        """The conversation of `record` is over, and what it proposed with it."""
        for name in [name for name, one in list(self.held.items()) if one.record == record]:
            self.held.pop(name, None)

    # ----------------------------------------------------------------------- answering

    @contextlib.contextmanager
    def _taken(self, name: str) -> Iterator[Proposal]:
        """The proposal, for one answer alone. It waits again where that answer came to nothing."""
        one = self.held.pop(name, None)
        if one is None:
            raise _gone("this proposal was answered already, or its conversation is over")
        try:
            yield one
        except BaseException:
            self._hold(one)
            raise

    def accept(self, name: str, *, text: str, digest: str, words: str | None = None,
               purpose: str | None = None) -> dict[str, Any]:  # fmt: skip
        """Make the change `name` in `text`, what the window's editor holds of a file with this
        `digest`, and write it: in the `words` the person took, and as it was proposed where they
        are None. They can also put right what it is for."""
        with self._taken(name) as one:
            took = one.words if words is None else texts._as_held(words)
            edit = Edit(one.file, one.passage, took, purpose or one.purpose)
            with _alone(one.folder):
                return one.taken(edit, text, digest)

    def refuse(self, name: str, *, why: str | None = None, by: str | None = None) -> None:
        """The person does not want it, and may say why, and which author says so."""
        with self._taken(name) as one:
            one.refused(why, by)

    # ------------------------------------------------------------------ what was left

    def unfinished(self, folder: Path) -> dict[str, Any]:
        """Put right each change that was being written when an engine stopped, in the paper
        `folder` is in: how many are `settled`, those `offered` again as proposals, those the
        person is to be asked about (`asks`), and the files of those left for the next opening
        (`unread`)."""
        root = _root(folder)
        found: dict[str, Any] = {"settled": 0, "offered": [], "asks": [], "unread": []}
        with _alone(root):
            for left in _left(root):
                try:
                    self._put_right(root, left, found)
                except (jobs.Refused, AssistantRecordError):
                    found["unread"].append(left.row["file"])
        return found

    def _put_right(self, root: Path, left: _Left, found: dict[str, Any]) -> None:
        mark, file = left.mark, left.row["file"]
        now = _digest(root, file)
        if now == mark.after:
            ai_use_record.finished(left.record, left.row["id"])
            found["settled"] += 1
            return
        if now == mark.before:
            row = left.row
            edit = Edit(file, mark.passage, mark.words, row["purpose"])
            with contextlib.suppress(NotMade):
                again = changes.told(root, lambda: _proposal(
                    root, edit, proposed=row["proposed"], why=None, record=left.record,
                    answered=row.get("answered")))  # fmt: skip
                ai_use_record.withdrawn(left.record, row["id"])
                found["offered"].append(self._hold(again).as_data())
                return
        found["asks"].append(left.as_data())

    def settle(self, folder: Path, change: str, *, is_in: bool) -> None:
        """The person said of one of `asks` whether the change is in the text."""
        root = _root(folder)
        with _alone(root):
            left = next((one for one in _left(root) if one.name == change), None)
            if left is None:
                raise _gone("nothing is left to say of this change")
            does = ai_use_record.finished if is_in else ai_use_record.withdrawn
            try:
                does(left.record, left.row["id"])
            except AssistantRecordError as error:
                raise _not_recorded(error) from None


# ------------------------------------------------------------------------- making one


def _asked(given: Mapping[str, Any]) -> dict[str, str]:
    """What the model gave the tool, its lines ended as an editor's are, or `NotMade` that says
    what it takes."""
    names = PROPOSE_EDIT.schema["required"]
    whole = set(given) == set(names) and all(isinstance(one, str) for one in given.values())
    if not whole or given["purpose"] not in PURPOSES or len(given["why"]) > _WHY:
        raise NotMade(MALFORMED, "propose_edit takes `file`, `passage`, `words` and `why`, each as "
                      f"text, `why` in {_WHY:,} characters at most, and `purpose`, one of "
                      f"{', '.join(PURPOSES)}")  # fmt: skip
    try:
        guard.writable("".join(given.values()))
    except ContractError as error:
        raise NotMade(MALFORMED, str(error)) from None
    return {name: texts._as_held(one) for name, one in given.items()}


def _proposal(folder: Path, edit: Edit, *, proposed: str, why: str | None, record: Path,
              answered: str | None) -> Proposal:  # fmt: skip
    """The change `edit`, made on the file as it is saved. What stops it is for `changes.told`."""
    root, path = texts._own(texts.Asked(folder, edit.file))
    held = texts.read(texts.Asked(root, edit.file))
    made = changes.made(root, path, edit, held["text"])
    return Proposal(
        secrets.token_hex(8), root, edit.file, held["digest"], made.section, edit.passage,
        edit.words, proposed, why, edit.purpose, made.report, record, answered,
    )  # fmt: skip


def checked(one: Proposal, edit: Edit, text: str, digest: str) -> Checked:
    """`edit` made in `text`, what the window holds of a file with this `digest`, or `jobs.Refused`
    that says why it may not be."""
    asked = texts.Asked(one.folder, one.file, digest=digest)
    root, path = texts._own(asked, then=texts.SAVED)
    was = texts._held(asked, path, texts.SAVED)
    if was is None or texts._digest(was) != digest:
        raise texts._changed(one.file, was, texts.SAVED)
    try:
        made = changes.made(root, path, edit, texts._as_held(text))
    except NotMade as no:
        raise jobs.Refused(str(no), NOT_TAKEN,
                           {"why": no.code, "report": _as_data(no.report)}) from None  # fmt: skip
    return Checked(asked, root, path, was, made)


def _accepted(one: Proposal, edit: Edit, text: str, digest: str) -> dict[str, Any]:
    """The change in the record, in the text, and its mark taken off."""
    ready = checked(one, edit, text, digest)
    asked, root, path, made = ready.asked, ready.root, ready.path, ready.made
    mark = Unfinished(digest, texts._digest(ready.new), hold.computer(), edit.passage, edit.words)
    taken = changes.taken(one.passage, one.proposed, edit.words)
    try:
        change = ai_use_record.accepted(one.record, Change(
            edit.purpose, one.file, made.section, one.proposed, taken, one.answered, mark))
    except (AssistantRecordError, ValueError) as error:
        raise _not_recorded(error) from None  # fmt: skip
    try:
        saved = texts._saved(replace(asked, text=made.text), root, path)
    except Exception:
        # A disk on a network can say that it failed and have written all the same. Then the mark
        # stays for the next opening, which finds the change in the text.
        if texts._digest_at(path) != mark.after:
            with contextlib.suppress(AssistantRecordError):
                ai_use_record.withdrawn(one.record, change)
        raise
    with contextlib.suppress(AssistantRecordError):
        ai_use_record.finished(one.record, change)
    return {**saved, "text": made.text, "taken": taken}


# ----------------------------------------------------------------------- what was left


@dataclass(frozen=True)
class _Left:
    """A change of this computer's whose record still has its mark."""

    record: Path
    row: dict[str, Any]

    @property
    def name(self) -> str:
        return f"{self.record.stem}/{self.row['id']}"

    @property
    def mark(self) -> Unfinished:
        return Unfinished(**self.row["unfinished"])

    def as_data(self) -> dict[str, Any]:
        return {"change": self.name, "file": self.row["file"], "section": self.row["section"],
                "accepted_on": self.row["accepted_on"], "passage": self.mark.passage,
                "words": self.mark.words}  # fmt: skip


def _left(root: Path) -> list[_Left]:
    """Each change marked by this computer, in a record that can be gone by."""
    this = hold.computer()
    return [_Left(record.path, row) for record in ai_use_record.marked(root) if not record.why
            for row in record.holds["changes"]
            if row.get("unfinished", {}).get("computer") == this]  # fmt: skip


def _digest(root: Path, file: str) -> str | None:
    """Of what a record's file holds, and None where it is gone or was never the paper's."""
    path = root / file
    if not texts._inside(path, root):
        return None
    held = texts._held(texts.Asked(root, file), path, texts.SAVED)
    return None if held is None else texts._digest(held)


def _root(folder: Path) -> Path:
    from manuscript_guard.contracts import find_root

    try:
        return find_root(folder)
    except (ContractError, OSError) as error:
        raise JsonRpcInvalidParams(str(error)) from None


@contextlib.contextmanager
def _alone(root: Path) -> Iterator[None]:
    try:
        with hold.alone(jobs.folder_key(root), _WRITING):
            yield
    except hold.Held:
        raise jobs.Refused("another window is writing a change in this paper: try again in a "
                           "moment", jobs.BUSY, {"folder": str(root)}) from None  # fmt: skip


def _gone(said: str) -> jobs.Refused:
    return jobs.Refused(said, NOT_TAKEN, {"why": GONE, "report": None})


def _not_recorded(error: Exception) -> jobs.Refused:
    return jobs.Refused(str(error), texts.NOT_SAVED, {"file": None})


__all__ = ["GONE", "NOT_TAKEN", "PROPOSE_EDIT", "Proposal", "Proposals", "told_to_the_model"]
