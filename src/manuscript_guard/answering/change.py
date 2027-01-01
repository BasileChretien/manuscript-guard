"""`respond --point`: one point of a revision round added, changed or taken out; and, for
`respond --divided`, any other edit of a round's file (`changed_by`); and of any other file of
the authors' (`rewritten`), which `review --answer` writes a finding's answer through.

It writes the round's file and no other, and only where the file is the one that was read
(`text_files.TextFiles`). The rest of the file stays as it was typed (`points.edited`), what the
round records of the manuscript as submitted among it. It decides nothing of what it wrote: a
claim that does not hold is written, and G13 refuses it, as it would one typed by hand.
"""

from __future__ import annotations

import codecs
import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.answering.points import Edit, PointRefusedError, edited
from manuscript_guard.contracts._schema import (
    ContractError,
    decoded,
    structured,
    validate,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.revision import rounds
from manuscript_guard.said import say
from manuscript_guard.text_files import TextChangedError, TextFiles

#: The schema of a round's file.
ROUND = "revision"


@dataclass(frozen=True)
class Written:
    """What was written: in which file, whether it is another text than was there, and the
    SHA-256 of what the file then holds."""

    path: Path
    changed: bool
    digest: str


def change(
    project: Project, edit: Edit, *, number: int | None = None, digest: str | None = None
) -> Written:
    """Do `edit` to round `number`, the last where none is given."""
    return changed_by(project, lambda text: edited(text, edit), number=number, digest=digest)


def changed_by(
    project: Project, new_text: Callable[[str], str], *, number: int | None = None,
    digest: str | None = None,
) -> Written:  # fmt: skip
    """What `new_text` makes of the file of round `number`, the last where none is given, in
    its place. With `digest`, the SHA-256 of the file as whoever asks read it, nothing is
    written to another."""
    return rewritten(_round(project, number), project.root, new_text, digest=digest)


def rewritten(
    path: Path, root: Path, new_text: Callable[[str], str], *, schema: str = ROUND,
    digest: str | None = None, along: Mapping[Path, tuple[bytes, bytes]] | None = None,
) -> Written:  # fmt: skip
    """What `new_text` makes of the file at `path`, in its place, where it has the form
    `schema` gives before and after. With `digest`, as `changed_by` holds it. `along` is other
    files, what each held as it was read and what it is to hold: all are written, or none."""
    also = along or {}
    files = TextFiles.at([path], root)
    files = replace(files, held={**files.held, **{one: was for one, (was, _new) in also.items()}})
    data = files.held[path]
    if data is None:
        raise PointRefusedError(say("{file} could not be read", file=path.name))
    found = hashlib.sha256(data).hexdigest()
    if digest is not None and found != digest.strip().lower():
        raise TextChangedError(say(
            "{file} has changed since it was read, so nothing was written. Read it again.",
            file=path.name))  # fmt: skip
    mark = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
    text = decoded(path, data[len(mark) :])
    said = _unlike(text, path, schema)
    if said:
        raise PointRefusedError(say(
            "{file} does not have the form of a round: {why}. Put that right first"
            if schema == ROUND
            else "{file} does not have the form of a review's record: {why}. Put that right first",
            file=path.name, why=said))  # fmt: skip
    new = new_text(text)
    said = _unlike(new, path, schema)
    if said:
        raise PointRefusedError(say(
            "nothing was written, since the round would no longer have its form: {why}"
            if schema == ROUND
            else "nothing was written, since the record would no longer have its form: {why}",
            why=said))  # fmt: skip
    if new == text and not also:
        return Written(path, False, found)
    data = mark + new.encode("utf-8")
    files.write({**{one: new_one for one, (_was, new_one) in also.items()}, path: data})
    return Written(path, True, hashlib.sha256(data).hexdigest())


def _round(project: Project, number: int | None) -> Path:
    held = dict(rounds(project))
    if not held:
        raise PointRefusedError(say(
            "there is no revision round; `manuscript-guard respond --open` starts one"
        ))  # fmt: skip
    if number is None:
        return held[max(held)]
    if number not in held:
        raise PointRefusedError(say("there is no round {round}", round=number))
    return held[number]


def _unlike(text: str, path: Path, schema: str) -> str | None:
    """The first thing in `text` that no file of `schema` holds, or None. What stands there may be
    a reviewer's words, which go into no error (`letter/enter`): the place alone is said, or
    what is missing."""
    try:
        report = validate(structured(path, text), schema, path)
    except ContractError as error:
        mark = getattr(error.__cause__, "problem_mark", None)
        return say("it cannot be read as YAML") if mark is None else say(
            "line {line} cannot be read as YAML", line=mark.line + 1)  # fmt: skip
    if report.ok:
        return None
    message = report.findings[0].message
    where, _, said = message.partition(": ")
    return message if said.endswith("is a required property") else say(
        "{where} is not what a round holds there" if schema == ROUND
        else "{where} is not what a review's record holds there", where=where)  # fmt: skip


__all__ = ["Edit", "PointRefusedError", "Written", "change", "changed_by", "rewritten"]
