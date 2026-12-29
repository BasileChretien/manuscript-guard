"""A journal's letter for a front end: `letter/divide` divides a text a person pasted into the
points of its reviewers, as `respond --letter FILE --json` divides a file (`letters`), and
`letter/enter` puts the points in the open round once the person has put them right, as `respond
--divided` does.

The first takes no folder and writes nothing; the second writes the round's file alone. The
letter is confidential: its text is in no log, no command line and no message of an error. So
`letter/enter` is no job, whose values are a command line, and a long letter would not fit one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.letters import into_round, told
from manuscript_guard.letters.source import LetterUnreadable, of_text
from manuscript_guard.serve import jobs, texts
from manuscript_guard.text_files import TextChangedError, TextNotWrittenError

DIVIDE = "letter/divide"
ENTER = "letter/enter"


@dataclass(frozen=True)
class Pasted:
    text: str = field(repr=False)


@dataclass(frozen=True)
class Entered:
    """A letter as a person has divided it, and the round its points go in: the last where
    `round` is None, whose file is still the one with `digest`."""

    folder: Path | None
    digest: str
    round: int | None
    text: str = field(repr=False)
    divided: dict[str, Any] = field(repr=False)


def asked(params: Any, request: str = DIVIDE) -> Pasted:
    """The text to divide, or `JsonRpcInvalidParams` saying what is wrong with what was given."""
    text = params.get("text") if isinstance(params, dict) else None
    if not isinstance(text, str):
        raise JsonRpcInvalidParams(f"{request} takes `text`, as text")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise JsonRpcInvalidParams(f"{request}: `text` holds half of a character") from None
    return Pasted(text)


def entering(params: Any) -> Entered:
    """What `letter/enter` is asked, or `JsonRpcInvalidParams` as for `asked`."""
    text = asked(params, ENTER).text
    digest, number, divided = (params.get(name) for name in ("digest", "round", "divided"))
    if not isinstance(digest, str):
        raise JsonRpcInvalidParams(f"{ENTER} takes `digest`, as text")
    if number is not None and (isinstance(number, bool) or not isinstance(number, int)):
        raise JsonRpcInvalidParams(f"{ENTER} takes `round`, as a whole number")
    try:
        json.dumps(divided, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise JsonRpcInvalidParams(f"{ENTER}: `divided` holds half of a character") from None
    return Entered(jobs.folder_of(params.get("folder")), digest, number, text, divided)


def divide(pasted: Pasted) -> dict[str, Any]:
    try:
        return told.document(of_text(pasted.text))
    except LetterUnreadable as error:
        raise JsonRpcInvalidParams(f"{DIVIDE}: {error}") from None


def enter(given: Entered) -> dict[str, Any]:
    """Put the points in the round, and say how many, with the digest its file then has."""
    from manuscript_guard.contracts import load_project

    try:
        reviewers = into_round.divided(given.divided, of_text(given.text))
        project, _ = load_project(given.folder)
        done = into_round.put_in(project, reviewers, number=given.round, digest=given.digest)
    except TextChangedError as error:
        raise jobs.Refused(str(error), texts.CHANGED) from None
    except TextNotWrittenError as error:
        raise jobs.Refused(str(error), texts.NOT_SAVED) from None
    except (ContractError, LetterUnreadable, OSError) as error:
        raise JsonRpcInvalidParams(f"{ENTER}: {error}") from None
    file = done.written.path.relative_to(project.root).as_posix()
    return {"file": file, "digest": done.written.digest, "added": done.added, "kept": done.kept}
