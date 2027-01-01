"""A person's reading for a front end: `reading/finish` files it whole and seals it, as `review
--finished` does (`finished_reading`), and `figure/finish` files that of a figure
(`finished_figure`).

Neither is a job: the values of one are a command line, which other programs of the computer can
read and which Windows ends at 32,767 characters. What the person wrote is in no log and no message.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.serve import jobs, texts
from manuscript_guard.text_files import TextChangedError, TextNotWrittenError

FINISH, FIGURE = "reading/finish", "figure/finish"


@dataclass(frozen=True)
class Asked:
    """A finished reading of the paper in `folder`, or of a figure of it, as `request` says; with
    `look`, only what would be filed."""

    folder: Path | None
    look: bool
    reading: Any = field(repr=False)
    request: str = FINISH


def asked(params: Any, request: str = FINISH) -> Asked:
    """What `request` is asked, or `JsonRpcInvalidParams` saying what is wrong with it."""
    given = params if isinstance(params, dict) else {}
    look = given.get("look", False)
    if not isinstance(look, bool):
        raise JsonRpcInvalidParams(f"{request} takes `look`, as true or false")
    return Asked(jobs.folder_of(given.get("folder")), look, given.get("reading"), request)


def finish(given: Asked) -> dict[str, Any]:
    """File it, and say where; and of a reading of the manuscript, what became of the quote of
    each finding."""
    from manuscript_guard import finished_figure, finished_reading
    from manuscript_guard.contracts import load_project

    of_a_figure = given.request == FIGURE
    file_it = finished_figure.finish if of_a_figure else finished_reading.finish
    try:
        project, _ = load_project(given.folder)
        done = file_it(project, given.reading, look=given.look)
    except TextChangedError as error:
        raise jobs.Refused(str(error), texts.CHANGED) from None
    except TextNotWrittenError as error:
        raise jobs.Refused(str(error), texts.NOT_SAVED) from None
    except (ContractError, OSError) as error:
        raise JsonRpcInvalidParams(f"{given.request}: {error}") from None
    if isinstance(done, finished_figure.Finished):
        return {"file": done.file, "filed": done.filed, "earlier": done.earlier}
    return {"file": done.path.relative_to(project.root).as_posix(), "filed": done.filed,
            "findings": done.findings(), "not_printed": done.not_printed()}  # fmt: skip
