"""`respond --point`: one point of a revision round added, changed or taken out.

It writes the round's file and no other, and only where the file is the one that was read
(`text_files.TextFiles`). The rest of the file stays as it was typed (`points.edited`), what the
round records of the manuscript as submitted among it. It decides nothing of what it wrote: a
claim that does not hold is written, and G13 refuses it, as it would one typed by hand.
"""

from __future__ import annotations

import codecs
import hashlib
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.answering.points import Edit, PointRefusedError, edited
from manuscript_guard.contracts._schema import decoded, structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.revision import rounds
from manuscript_guard.said import say
from manuscript_guard.text_files import TextFiles


@dataclass(frozen=True)
class Written:
    """What was written: in which file, and whether it is another text than was there."""

    path: Path
    changed: bool


def change(
    project: Project, edit: Edit, *, number: int | None = None, digest: str | None = None
) -> Written:
    """Do `edit` to round `number`, the last where none is given. With `digest`, the SHA-256 of
    the file as whoever asks read it, nothing is written to another."""
    path = _round(project, number)
    files = TextFiles.at([path], project.root)
    data = files.held[path]
    if data is None:
        raise PointRefusedError(say("{file} could not be read", file=path.name))
    if digest is not None and hashlib.sha256(data).hexdigest() != digest.strip().lower():
        raise PointRefusedError(say(
            "{file} has changed since it was read, so nothing was written. Read it again.",
            file=path.name))  # fmt: skip
    mark = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
    text = decoded(path, data[len(mark) :])
    said = _unlike_a_round(text, path)
    if said:
        raise PointRefusedError(say(
            "{file} does not have the form of a round: {why}. Put that right first",
            file=path.name, why=said))  # fmt: skip
    new = edited(text, edit)
    said = _unlike_a_round(new, path)
    if said:
        raise PointRefusedError(say("nothing was written, since the round would no longer have "
                                    "its form: {why}", why=said))  # fmt: skip
    if new == text:
        return Written(path, False)
    files.write({path: mark + new.encode("utf-8")})
    return Written(path, True)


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


def _unlike_a_round(text: str, path: Path) -> str | None:
    """The first thing in `text` that no round's file holds, or None."""
    report = validate(structured(path, text), "revision", path)
    return None if report.ok else report.findings[0].message


__all__ = ["Edit", "PointRefusedError", "Written", "change"]
