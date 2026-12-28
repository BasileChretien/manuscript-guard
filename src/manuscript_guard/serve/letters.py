"""A journal's letter for a front end: `letter/divide` divides a text a person pasted into the
points of its reviewers, as `respond --letter FILE --json` divides a file (`letters`).

It takes no folder and writes nothing. The letter is confidential: its text is in no log, no
command line and no message of an error, and is not kept.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard.letters import told
from manuscript_guard.letters.source import LetterUnreadable, of_text

DIVIDE = "letter/divide"


@dataclass(frozen=True)
class Pasted:
    text: str = field(repr=False)


def asked(params: Any) -> Pasted:
    """The text to divide, or `JsonRpcInvalidParams` saying what is wrong with what was given."""
    text = params.get("text") if isinstance(params, dict) else None
    if not isinstance(text, str):
        raise JsonRpcInvalidParams(f"{DIVIDE} takes `text`, as text")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise JsonRpcInvalidParams(f"{DIVIDE}: `text` holds half of a character") from None
    return Pasted(text)


def divide(pasted: Pasted) -> dict[str, Any]:
    try:
        return told.document(of_text(pasted.text))
    except LetterUnreadable as error:
        raise JsonRpcInvalidParams(f"{DIVIDE}: {error}") from None
