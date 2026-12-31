"""The beginning of a referee's report, from one reading of the paper by a model on this computer
(`confidential_model.py`): the paragraphs that `audit --report-draft` is made of, so that the same
code writes both files.

Each paragraph of the model's begins with `MODEL_S`. Whoever deletes that word takes the paragraph
over, and `compare --comments` takes one that still has it for the draft's. What the paper should
become, and what is for the editor alone, are headings with nothing under them: the model was not
asked, and what it said of it is left out.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard import __version__
from manuscript_guard.auditing.draft import (
    HEADING,
    MODEL,
    MODEL_S,
    NOTE,
    POINT,
    QUOTED,
    SAID,
    UNDER,
    Block,
    Draft,
)
from manuscript_guard.contracts import ContractError

FIRST = (f"Draft from manuscript-guard {__version__}: what a language model said of the paper. It "
         "is often wrong, and the judgement is yours.")  # fmt: skip
VERDICT, WRITTEN, EDITOR = ("Whether the paper should be published", "How this report was written",
                            "For the editor alone")  # fmt: skip


def draft(record: Mapping[str, Any], newest: int | None) -> Draft:
    """The draft from a reading as it is kept; `newest` is the folder's newest version."""
    name = record["model"]["name"]
    return Draft([
        Block(NOTE, FIRST),
        *_read(record, newest),
        Block(HEADING, "What the paper claims"),
        Block(SAID, "The model's summary is left out: it says what should become of the paper.")
        if record["summary_apart"] else _model(record["summary"]),
        Block(HEADING, "Points"),
        *_points(record),
        Block(HEADING, VERDICT),
        Block(HEADING, WRITTEN),
        # What it did, and nothing of what the reviewer did, which nothing here can know.
        Block(SAID, f"The language model {name}, run with Ollama on the reviewer's own computer, "
              "read the text of the paper and wrote a first version of parts of this report.",
              own=False),
        Block(HEADING, EDITOR),  # the last, so that it can be cut off
    ])  # fmt: skip


def _model(text: str) -> Block:
    return Block(MODEL, f"{MODEL_S} {' '.join(text.split())}", own=False)


def _read(record: Mapping[str, Any], newest: int | None) -> list[Block]:
    version, files = record["version"], ", ".join(one["path"] for one in record["files"])
    which = f"version {version} of the paper" if version else "of the paper"
    older = version is not None and newest is not None and version < newest
    lines = [f"{record['model']['name']}, which Ollama ran on this computer, read {which} on "
             f"{record['day']}: {files}.",
             *([f"The newest version in the folder is {newest}: look for each point in it."]
               if older else []),
             *([f"Not read: {', '.join(record['not_read'])}."] if record["not_read"] else []),
             *(f"{one[0].upper()}{one[1:].rstrip('.')}." for one in record["notes"])]  # fmt: skip
    if record["to_a_model"]:
        places = record["to_a_model"]
        lines.append("Words that tell a model what to do stand in "
                     f"{'one place' if places == 1 else f'{places} places'} of the paper: doubt "
                     "all that the model says.")  # fmt: skip
    return [Block(SAID, f"Each paragraph that the model wrote begins with {MODEL_S}. Look at what "
                  "it says in the paper. To take one over, put it in your own words and delete "
                  f"{MODEL_S}. Delete the others."),
            *(Block(POINT, line, own=False) for line in lines)]  # fmt: skip


def _points(record: Mapping[str, Any]) -> list[Block]:
    """The points as they are kept: by file and section, the major ones first in each."""
    blocks: list[Block] = []
    place: tuple[str, str | None] | None = None
    for one in record["points"]:
        if (one["file"], one["section"]) != place:
            place = one["file"], one["section"]
            of = f" ({one['file']})" if len(record["files"]) > 1 else ""
            blocks.append(Block(UNDER, f"{one['section'] or 'In no section'}{of}", own=False))
        blocks += [_model(f"{one['severity'].capitalize()}: {one['point']}"),
                   Block(QUOTED, " ".join(one["quote"].split()), own=False)]  # fmt: skip
    if not record["points"]:
        blocks.append(Block(SAID, "No point of the model's can be used."))
    apart = len(record["apart"])
    if apart:
        blocks.append(Block(SAID, f"Left out: {apart} of its points, whose words are not in the "
                            "paper or that say what should become of it."))  # fmt: skip
    return blocks


@dataclass(frozen=True)
class Kept:
    """The newest reading in a marked folder: its path from there, and what it holds. `newest` is
    the newest version in the folder's list, None where that cannot be read."""

    folder: Path
    newest: int | None
    name: str
    record: dict[str, Any]


def kept(folder: Path) -> Kept:
    """An error where the folder has no reading, or one that is not as it was written."""
    from manuscript_guard.confidential_folder import show
    from manuscript_guard.contracts._schema import validate

    found = show(folder)
    if not found.readings:
        raise ContractError(f"{found.folder} holds no reading by a model. `confidential read "
                            "--model` makes one. Nothing was written")  # fmt: skip
    name = found.readings[-1]
    at = found.folder / name
    try:
        record = json.loads(at.read_bytes())
    except (OSError, ValueError) as error:
        raise ContractError(f"{at} cannot be read ({error}). Nothing was written") from None
    wrong = validate(record, "confidential-reading", at).findings
    if wrong:
        raise ContractError(f"{at} is not as it was written: {wrong[0].message}. Nothing was "
                            "written")  # fmt: skip
    return Kept(found.folder, len(found.versions) if found.versions else None, name, record)
