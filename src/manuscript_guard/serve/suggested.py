"""The wordings a round of the review panel asks for, taken or refused at their place in the text.

`review/suggestions` answers what `review --suggestions --json` prints, and holds a change for each
wording that can be put in, in the shape of one the assistant proposes. The person answers it as
they answer those (`assistant/accept`, `assistant/refuse`), and no model can: whole, in part or in
their own words, and it is checked as it would then be (`changes.made`).

**The text and the reading's record are written together**, or neither is: accepting a wording is
the answer to its finding (`answering.taken`). Nothing is left to be put right as with the
assistant's changes. An engine killed between the two files leaves the wording in the text and the
finding open, and the list then says that the text reads so.

A wording that is refused without a reason leaves no trace in the record, and its finding stays
open. It is not offered again while this `serve` runs, and is named with the finding's answer if
another of its wordings is taken.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard import suggestions_told
from manuscript_guard.answering import taken
from manuscript_guard.answering.change import rewritten
from manuscript_guard.answering.points import PointRefusedError
from manuscript_guard.contracts import Project, load_project
from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.reworded import of_a_text
from manuscript_guard.serve import changes, jobs, proposed, texts
from manuscript_guard.serve.changes import EDITING, Edit
from manuscript_guard.serve.proposals import NOT_TAKEN, Proposal, _alone, checked
from manuscript_guard.suggestions import Edit as Asked
from manuscript_guard.suggestions import SuggestionsError
from manuscript_guard.suggestions_told import STANDS, Place, Told, Wording
from manuscript_guard.text_files import TextChangedError, TextNotWrittenError

OFFER = "review/suggestions"
SCHEMA = "review-suggestions-offered"
#: Why a wording is not taken, beside `changes`' codes: its finding is not as it was read.
ANSWERED = "answered"

#: The wordings turned down while this `serve` runs: each by its record, its finding's place there
#: and its own.
TurnedDown = dict[tuple[Path, int, int], Asked]


@dataclass(frozen=True)
class Suggested(Proposal):
    """A reader's wording that waits for the person's answer."""

    asked: Asked = field(repr=False)
    #: What `passage` has around the reader's words, where they alone are in the file twice.
    before: str = field(repr=False)
    after: str = field(repr=False)
    turned_down: TurnedDown = field(repr=False, compare=False)

    def taken(self, edit: Edit, text: str, digest: str) -> dict[str, Any]:
        """The wording in the text, and in the answer to its finding. It is other words for a
        passage, and no new sentence, for which `changes` lets a result in."""
        if edit.purpose != EDITING:
            raise JsonRpcInvalidParams(
                "`purpose` is for a change the assistant proposes: a wording a reviewer asked for "
                "is other words for a passage")  # fmt: skip
        ready = checked(self, edit, text, digest)
        self._still_there(ready.path, texts._as_held(text))
        how = changes.taken(self.passage, self.words, edit.words)
        words = edit.words
        if words.startswith(self.before) and words.endswith(self.after):
            words = words[len(self.before) : len(words) - len(self.after)]
        said = {changes.IN_PART: taken.IN_PART, changes.CHANGED: taken.IN_THEIR_WORDS}.get(how, "")
        others = [one for (record, place, _index), one in self.turned_down.items()
                  if (record, place) == (self.record, self.asked.place)]  # fmt: skip
        self._answers(
            lambda typed: taken.accepted(typed, self.asked, words, said, date.today(), others),
            {ready.path: (ready.was, ready.new)})  # fmt: skip
        return {"file": self.file, "digest": texts._digest(ready.new), "text": ready.made.text,
                "taken": how}  # fmt: skip

    def _still_there(self, path: Path, text: str) -> None:
        """That the passage, which is looked for to the letter, is where the reader's words have
        their place in `text` as it is now, or `jobs.Refused`: it can be in a comment since."""
        start = text.find(self.passage) + len(self.before)
        shown = Place(path, start, start + len(self.passage) - len(self.before) - len(self.after))
        now = suggestions_told.placed(suggestions_told.Text({path: text}), self.asked)
        if now.state == STANDS and now.places == (shown,):
            return
        said = now.why[1] if now.why else (
            "the text has changed where the wording was shown: ask for the round's wordings again")
        raise jobs.Refused(said, NOT_TAKEN, {"why": changes.NO_PLACE, "report": None})

    def refused(self, why: str | None, by: str | None) -> None:
        """Without a reason, nothing is written. With one, it is why the finding is left as it is,
        and `by` the author who says so."""
        from manuscript_guard.answering.finding import Answer, _fields

        def new_text(typed: str) -> str:
            if taken.has_one(typed, self.asked):
                return taken.turned_down(typed, self.asked, why, date.today())
            if why is None:
                return typed
            said = Answer(self.asked.finding, left=why, by=by, place=self.asked.place)
            project, _ = load_project(self.folder)
            return taken.left(typed, self.asked, _fields(project, said, date.today()))

        with _alone(self.folder):
            self._answers(new_text)
        self.turned_down[(self.record, self.asked.place, self.asked.index)] = self.asked

    def _answers(self, new_text: Any, along: Mapping[Path, tuple[bytes, bytes]] | None = None
                 ) -> None:  # fmt: skip
        try:
            rewritten(self.record, self.folder, new_text, schema="review", along=along)
        except PointRefusedError as error:
            raise jobs.Refused(str(error), NOT_TAKEN, {"why": ANSWERED, "report": None}) from None
        except TextChangedError as error:
            raise jobs.Refused(str(error), texts.CHANGED, {"file": self.file}) from None
        except (TextNotWrittenError, ContractError, OSError) as error:
            raise jobs.Refused(str(error), texts.NOT_SAVED, {"file": self.file}) from None


def offered(paper: Path, number: int | None, turned_down: TurnedDown
            ) -> tuple[dict[str, Any], list[Suggested]]:  # fmt: skip
    """What `review/suggestions` answers of round `number`, or of the last, and what it holds."""
    try:
        project, _ = load_project(paper)
        told = suggestions_told.told(project, number)
        held = list(_changes(project, told, turned_down))
    except (SuggestionsError, ContractError, OSError) as error:
        raise JsonRpcInvalidParams(f"{OFFER}: {error}") from None
    return {
        "suggestions": suggestions_told.as_data(project, told),
        "proposals": [{"suggestion": at, "change": one.as_data()} for at, one in held],
    }, [one for _at, one in held]  # fmt: skip


def _changes(project: Project, told: Told, turned_down: TurnedDown
             ) -> Iterator[tuple[int, Suggested]]:  # fmt: skip
    """A change for each wording that can be put in and is not decided, with its place in the
    list. None in a file where accepting it would be refused."""
    records: dict[Path, Any] = {}
    files: dict[Path, tuple[str, dict[str, Any], Mapping[str, int]] | None] = {}
    for at, one in enumerate(told.wordings, start=1):
        asked = one.edit
        if one.state != STANDS or _was_turned_down(asked, turned_down):
            continue
        if asked.record not in records:
            records[asked.record] = read_structured(asked.record)
        if not taken.open_to(records[asked.record]["findings"][asked.place - 1], asked):
            continue
        place = one.places[0]
        if place.path not in files:
            files[place.path] = _opened(project, place.path, told.text.raws[place.path])
        if (held := files[place.path]) is not None:
            yield at, _change(project.root, *held, told, one, turned_down)


def _opened(project: Project, path: Path, raw: str
            ) -> tuple[str, dict[str, Any], Mapping[str, int]] | None:  # fmt: skip
    """The name of a file of the text, what it says and its digest, and what a comparison of the
    whole of it counts: a wording changes none of these. None where `proposed` lets no change go,
    as in a file that a script writes or one outside the paper's folder."""
    name = suggestions_told.named(project, path)
    if not proposed.asked(project.root, name, raw).allowed:
        return None
    try:
        held = texts.read(texts.Asked(project.root, name))
    except JsonRpcInvalidParams:
        return None
    return name, held, of_a_text(path, raw, raw).counts


def _was_turned_down(asked: Asked, turned_down: TurnedDown) -> bool:
    """Another reading may have taken the place of the one a wording was turned down in."""
    one = turned_down.get((asked.record, asked.place, asked.index))
    return one is not None and (one.finding, one.old, one.new) == (
        asked.finding, asked.old, asked.new)  # fmt: skip


def _change(root: Path, file: str, held: dict[str, Any], counts: Mapping[str, int], told: Told,
            one: Wording, turned_down: TurnedDown) -> Suggested:  # fmt: skip
    place, asked = one.places[0], one.edit
    text = told.text.raws[place.path]
    first, last = _once(text, place.start, place.end)
    before, after = text[first : place.start], text[place.end : last]
    words = before + asked.new.strip() + after
    return Suggested(
        secrets.token_hex(8), root, file, held["digest"], told.text.section(place),
        text[first:last], words, words, asked.said, EDITING, replace(one.report, counts=counts),
        asked.record, None, asked, before, after, turned_down,
    )  # fmt: skip


def _once(text: str, start: int, end: int) -> tuple[int, int]:
    """The least of `text` around `start` and `end`, in whole words, that is in it once: a passage
    is looked for to the letter, in a comment and inside a longer word too."""
    first, last = start, end
    while text.count(text[first:last]) > 1 or text.find(text[first:last]) != first:
        if first == 0 and last == len(text):
            break
        first = text.rfind(" ", 0, max(first - 1, 0)) + 1
        after = text.find(" ", last + 1)
        last = len(text) if after < 0 else after
    return first, last


__all__ = ["ANSWERED", "OFFER", "SCHEMA", "Suggested", "TurnedDown", "offered"]
