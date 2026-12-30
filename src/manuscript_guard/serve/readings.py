"""A person's reading for a front end: `reading/finish` files it whole and seals it, as `review
--finished` does (`finished_reading`).

It is no job: a job's values are a command line, which other programs of the computer can read and
which Windows ends at 32,767 characters. What the person wrote is in no log and no message.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.serve import jobs, texts
from manuscript_guard.text_files import TextChangedError, TextNotWrittenError

FINISH = "reading/finish"


@dataclass(frozen=True)
class Asked:
    """A finished reading of the paper in `folder`; with `look`, only what would be found."""

    folder: Path | None
    look: bool
    reading: Any = field(repr=False)


def asked(params: Any) -> Asked:
    """What `reading/finish` is asked, or `JsonRpcInvalidParams` saying what is wrong with it."""
    given = params if isinstance(params, dict) else {}
    look = given.get("look", False)
    if not isinstance(look, bool):
        raise JsonRpcInvalidParams(f"{FINISH} takes `look`, as true or false")
    try:
        json.dumps(given.get("reading"), ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise JsonRpcInvalidParams(f"{FINISH}: `reading` holds half of a character") from None
    return Asked(jobs.folder_of(given.get("folder")), look, given.get("reading"))


def finish(given: Asked) -> dict[str, Any]:
    """File it, and say where, and what became of the quote of each finding."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.finished_reading import finish as file_it

    try:
        project, _ = load_project(given.folder)
        done = file_it(project, given.reading, look=given.look)
    except TextChangedError as error:
        raise jobs.Refused(str(error), texts.CHANGED) from None
    except TextNotWrittenError as error:
        raise jobs.Refused(str(error), texts.NOT_SAVED) from None
    except (ContractError, OSError) as error:
        raise JsonRpcInvalidParams(f"{FINISH}: {error}") from None
    return {"file": done.path.relative_to(project.root).as_posix(), "filed": done.filed,
            "findings": done.findings()}  # fmt: skip
