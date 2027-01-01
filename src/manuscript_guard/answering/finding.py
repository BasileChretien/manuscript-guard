"""`review --answer`: one finding of a reading, or one comment of a co-author, answered in the
record that holds it, and every other line of the record kept as it was typed.

Two answers count (G11), and a finding has one of them: what was done, or why it is left as it
is and which author decided that. What the reader wrote is sealed and an answer is outside the
seal, so nothing of it is touched. It decides nothing of what it wrote: whether what was done is
enough is nobody's to say but the authors', and G11 asks only that a finding has its answer.
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.answering.change import Written, rewritten
from manuscript_guard.answering.points import (
    PointRefusedError,
    _end,
    _holds_no_remark,
    _line_out,
    _read,
    _spliced,
    _value,
    _written,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.said import say

SCHEMA = "manuscript-guard/review-answer/1"
#: The keys of an answer, in the order they are written in.
KEYS = ("resolution", "resolved_on", "overridden", "overridden_by")
_ROUND = re.compile(r"round-\d+")


@dataclass(frozen=True)
class Answer:
    """The answer to one finding: what was `done`, or why it is `left` as it is and `by` which
    author, as `approve --as` takes a name. With neither, the answer it has is taken back.
    `place` is the finding's in its record, counted from 1, for one whose id another has too."""

    finding: str
    done: str | None = None
    left: str | None = None
    by: str | None = None
    place: int | None = None


@dataclass(frozen=True)
class Answered(Written):
    """What was written, the finding's place in its record, the answer it then has, by the names
    its record has for it, and the words of the one it took the place of."""

    place: int = 1
    answer: dict[str, str | None] | None = None
    instead: str | None = None

    def as_json(self, project: Project, finding: str) -> str:
        """What `review --answer --json` prints (`review-answer.schema.json`). In ASCII, for the
        reason `Report.to_json` gives."""
        return json.dumps({
            "schema": SCHEMA,
            "file": self.path.relative_to(project.root).as_posix(),
            "digest": self.digest,
            "id": finding,
            "place": self.place,
            "changed": self.changed,
            "answer": self.answer,
            "instead": self.instead,
        }, indent=2, ensure_ascii=True)  # fmt: skip


def answer(
    project: Project, record: str | Path, said: Answer, *, digest: str | None = None,
    today: date | None = None,
) -> Answered:  # fmt: skip
    """Write `said` in `record`, named from the project's root. With `digest`, the SHA-256 of
    the record as whoever asks read it, nothing is written to another."""
    path, schema = _record(project, record)
    fields = _fields(project, said, today or date.today())
    found: list[tuple[int, dict[str, Any], str | None]] = []

    def new_text(text: str) -> str:
        new, *rest = _answered(text, said, fields)
        found.append(tuple(rest))
        return new

    done = rewritten(path, project.root, new_text, schema=schema, digest=digest)
    at, after, before = found[0]
    now = {key: None if after.get(key) is None else str(after[key]) for key in KEYS}
    return Answered(done.path, done.changed, done.digest, at + 1, now if fields else None,
                    before if done.changed else None)  # fmt: skip


def _record(project: Project, record: str | Path) -> tuple[Path, str]:
    """The file `record` names, by the project's own root whichever way it was named (through a
    link, for one), and the schema of its kind, by the folder it is filed in.
    Refused outside `review/`, through a link that leads out of it, and on another computer,
    where it is not looked for."""
    from manuscript_guard.filed_comments import COMMENTS_DIR
    from manuscript_guard.gates.design_review import DESIGN_DIR
    from manuscript_guard.gates.review import review_root
    from manuscript_guard.other_computers import other_computer

    if other_computer(str(record), project.root):
        raise PointRefusedError(say(
            "{file} is on another computer, where nothing is looked for", file=str(record)))
    root = review_root(project).resolve()
    held = Path(os.path.normpath(project.root / record)).resolve()
    *folders, _name = held.relative_to(root).parts if held.is_relative_to(root) else ("",)
    schema = None
    if held.suffix == ".yaml" and folders:
        if len(folders) == 2 and folders[0] == COMMENTS_DIR:
            schema = "comments"
        elif _ROUND.fullmatch(folders[-1]) and folders[:-1] in ([], [DESIGN_DIR]):
            schema = "design-review" if folders[:-1] else "review"
    if schema is None:
        raise PointRefusedError(say(
            "{file} is no record of a reading, nor of a co-author's comments; they are in "
            "review/round-N/, review/design/round-N/ and review/comments/",
            file=str(record)))  # fmt: skip
    if not held.is_file():
        raise PointRefusedError(say("{file} is no file of the project", file=str(record)))
    return review_root(project) / held.relative_to(root), schema


def _fields(project: Project, said: Answer, today: date) -> dict[str, Any]:
    """What the finding's record then holds of `KEYS`."""
    from manuscript_guard.approvals import NoSuchAuthor, find_author, name_of

    if said.done is not None:
        if not said.done.strip():
            raise PointRefusedError(say("say what was done, in a sentence"))
        return {"resolution": said.done.strip(), "resolved_on": today}
    if said.left is None:
        return {}
    if not said.left.strip():
        raise PointRefusedError(say("say why it is left as it is, in a sentence"))
    if not (said.by or "").strip():
        raise PointRefusedError(say("say which author decides to leave it as it is"))
    try:
        by = name_of(find_author(project, said.by))
    except NoSuchAuthor as exc:
        raise PointRefusedError(str(exc)) from None
    return {"resolved_on": today, "overridden": said.left.strip(), "overridden_by": by}


def _answered(
    typed: str, said: Answer, fields: dict[str, Any], *, over_taken: bool = False
) -> tuple[str, int, dict[str, Any], str | None]:
    """`typed`, a record, with `fields` as the answer to the finding `said` names and its line
    ends as they were; which finding that is, and what it then holds; and the words of the
    answer it had. One that says a wording was taken is written over with `over_taken` alone."""
    from manuscript_guard.gates.ai_use import TAKEN

    ends = "\r\n" if "\r\n" in typed else "\n"
    given = typed
    if not typed.endswith("\n"):
        typed += ends
    before = _read(typed.replace("\r\n", "\n"))[1]
    finding, at = said.finding, _place(before, said)
    held = before["findings"][at]
    done, left = (str(held.get(key) or "").strip() for key in ("resolution", "overridden"))
    if done and left:
        raise PointRefusedError(say(
            "{finding} says both what was done and why it is left as it is; take one of them out "
            "of the file by hand first, so that neither goes unseen", finding=finding))  # fmt: skip
    words = done or left or None
    if not fields and not any(key in held for key in KEYS):
        raise PointRefusedError(say("{finding} has no answer to take back", finding=finding))
    if fields and _same(held, fields):
        return given, at, held, words
    if not over_taken and str(held.get("resolution") or "").lstrip().startswith(TAKEN):
        raise PointRefusedError(say(
            "the answer to {finding} says that a suggested wording was taken, and the "
            "statement on how AI was used counts it there; change it by hand if it is wrong",
            finding=finding))  # fmt: skip
    wanted = copy.deepcopy(before)
    wanted["findings"][at] = {
        **{key: value for key, value in held.items() if key not in KEYS}, **fields}  # fmt: skip
    text = typed.replace("\r\n", "\n")
    node = _node(text, at)
    if node.flow_style:
        raise PointRefusedError(say(
            "{finding} is written between braces; write it one `key: value` to a line",
            finding=finding))  # fmt: skip
    _no_remark_goes(text, node, fields, KEYS)
    for key in KEYS:
        if key not in fields and key not in held:
            continue
        # One key at a time, and the file read again before the next: each moves the others.
        text = typed.replace("\r\n", "\n")
        node = _node(text, at)
        pairs = {name.value: (name, value) for name, value in node.value}
        order = (*(name for name in pairs if name not in KEYS), *KEYS)
        splice = (_written(text, node, pairs, key, fields[key], order) if key in fields
                  else _line_out(text, node, key))  # fmt: skip
        typed = _spliced(typed, splice, ends)
    try:
        after = yaml.safe_load(typed)
    except yaml.YAMLError:
        after = None
    if after != wanted:
        raise PointRefusedError(say(
            "{finding} is laid out in a way this cannot answer without changing more; answer it "
            "in the file by hand", finding=finding))  # fmt: skip
    return typed, at, wanted["findings"][at], words


def _node(text: str, at: int) -> yaml.MappingNode:
    """The finding `at` of the record, as it is written."""
    return _value(yaml.compose(text, Loader=yaml.SafeLoader), "findings").value[at]


def _no_remark_goes(
    text: str, node: yaml.MappingNode, fields: dict[str, Any], keys: tuple[str, ...]
) -> None:
    """Refuses where a remark of the authors' would go with the answer that `fields` takes the
    place of, and nothing would say so: one among its words, and, of a field that is taken out, one
    beside them or under them. `keys` are those of an answer. Asked before anything is changed, so
    that the line is the file's."""
    for name, value in node.value:
        if name.value not in keys:
            continue
        _holds_no_remark(text, name.end_mark.index, value)
        if name.value in fields:
            continue
        found = text.find("#", _end(text, value), _line_out(text, node, name.value).end)
        if found >= 0:
            raise PointRefusedError(say(
                "a comment on line {line} of the file stands with the answer to take out, and "
                "would go with it; move it above the answer first",
                line=text.count("\n", 0, found) + 1))  # fmt: skip


def _place(document: dict, said: Answer) -> int:
    """Which finding of the record `said` names, counted from 0. A reader may give two one id."""
    found = [at for at, one in enumerate(document.get("findings") or [])
             if one["id"] == said.finding]  # fmt: skip
    if not found:
        raise PointRefusedError(say(
            "the record has no finding {finding}", finding=said.finding))  # fmt: skip
    if said.place is not None and said.place - 1 not in found:
        raise PointRefusedError(say(
            "{finding} is not the finding at place {place} of the record, but at {places}",
            finding=said.finding, place=said.place,
            places=[str(at + 1) for at in found]))  # fmt: skip
    if said.place is None and len(found) > 1:
        raise PointRefusedError(say(
            "the record has more than one finding {finding}, at places {places}: say which with "
            "`--place`",
            finding=said.finding, places=[str(at + 1) for at in found]))  # fmt: skip
    return found[0] if said.place is None else said.place - 1


def _same(held: dict, fields: dict[str, Any]) -> bool:
    """Whether the finding has this answer already, whatever the day it was given."""
    return all(str(held.get(key) or "").strip() == fields.get(key, "")
               for key in KEYS if key != "resolved_on")  # fmt: skip


__all__ = ["Answer", "Answered", "PointRefusedError", "answer"]
