"""The scripts of the paper's analysis and of its figures, for an agent that checks the Methods
against them.

The person may let an agent read the analysis code, and never the data files (Basile, 2026-12-26,
"Also the analysis code"). What is given goes to a model's provider, so what is not known to be a
script is not given:

- **A closed list.** `scripts` walks the folders `paper.yaml` names for the analysis and for the
  figures (Basile, 2026-12-28) and lists what ends as a script does, and a script is given by its
  name in that list. A name that is not there is refused before anything of it is looked at, and
  nothing is said of what stands at it. A query of a database, a configuration and a lock file are
  on no list: they name servers and accounts more often than they say what was done.
- **Where it leads.** Once its links are followed, a script is a script still, and in one of the two
  folders, which are in the paper's: a link called `model.R` that leads to a table is left out.
- **What a notebook printed.** Its code and its notes are given and nothing else of it: no output,
  no attachment, no raw cell, no picture written into a note.
- **Keys.** Each key and password the engine recognises (`sent.keys`, `passwords`) is taken out. A
  password with no name beside it is not recognised, and nor are a server's name, a patient's
  initials or rows of data typed into a script: they are given with it
  (`docs/design/known-gaps.md`).
- **The data's custodian.** Where `paper.yaml` says that they restrict what is sent, no code is
  given: nothing here says which provider the agent sends it to, so whether they signed for that
  one cannot be asked. The app's assistant knows, and names the model (`to`): the code is then given
  where they signed for its provider (`panel.assistant.custodian`).
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project

#: The endings of a script: those of the statistics packages and languages an analysis is
#: written in, and the reports that hold its code.
SCRIPTS = frozenset({
    ".r", ".rmd", ".qmd", ".rnw", ".py", ".jl", ".m", ".do", ".ado", ".sas", ".sps", ".stan",
    ".bug", ".jags",
})  # fmt: skip
NOTEBOOK = ".ipynb"
#: Characters of code one answer holds: a script longer than that holds data, as a rule. And the
#: bytes of a notebook that is looked into, most of which are what it printed.
LARGEST, LARGEST_NOTEBOOK = 400_000, 50_000_000
#: Files and folders looked through for the scripts.
MOST = 50_000
#: Why a file that ends as a script does is not given.
ELSEWHERE = "a link out of the analysis and the figures"
NOT_A_SCRIPT = "a link to what is no script"
#: And why no script of the figures is.
FOLDER_ELSEWHERE = "the figures folder leads out of the paper's own"
LARGE, UNREADABLE = "too large to be a script", "it cannot be read as text"
OLD = "a notebook of before 2015: save it again in Jupyter"

#: A picture, or any other file, written into a note: as an address, whose letters may go on over
#: several lines, or drawn there. A drawing that does not end is left out to the note's end.
_WRITTEN_IN = re.compile(
    r"data:[\w.+-]+/[\w.+-]+(?:;[\w=.+-]+)*,\s*[^\s)\"'>]*(?:\s+[A-Za-z0-9+/=]{20,})*"
    r"(?:\s+[A-Za-z0-9+/]*=*(?=[)\"']))?|<svg\b.*?(?:</svg\s*>|\Z)", re.IGNORECASE | re.DOTALL)


#: What stands for a letter that could not be read.
_UNREAD = "\N{REPLACEMENT CHARACTER}"


class NotGiven(Exception):
    """Why a script, or any of them, is not given to an agent."""


@dataclass(frozen=True)
class Script:
    """A script by its path from the paper's folder, or why it is left out."""

    name: str
    path: Path
    why: str | None = None


def restricted(project: Project) -> bool:
    """Whether the data's custodian restricts what is sent. Whatever `paper.yaml` holds there but
    a plain no is taken for a yes."""
    custodian = project.paper.get("custodian")
    if not isinstance(custodian, dict):
        return custodian is not None
    return custodian.get("restricts_sending") not in (None, False)


def _held(project: Project, to: str | None) -> None:
    if not restricted(project):
        return
    from manuscript_guard.panel.assistant.agreement import chosen
    from manuscript_guard.panel.assistant.custodian import code_withheld
    from manuscript_guard.panel.custodian import restricts_sending
    from manuscript_guard.panel.providers import ConfigError

    if to is None or not restricts_sending(project):
        raise NotGiven(
            "the data custodian restricts what may be sent to a model's provider "
            "(`custodian: restricts_sending` in paper.yaml), and nothing says here to which one an "
            "agent sends the analysis code"
        )
    try:
        why = code_withheld(project, chosen(project, to))
    except ConfigError as unread:
        raise NotGiven(str(unread)) from None
    if why:
        raise NotGiven(why)


def scripts(project: Project, to: str | None = None) -> list[Script]:
    """Each script of the analysis and of the figures, by name, and those left out, each with why.
    A folder that is hidden or holds installed packages is not entered. `NotGiven` where the
    custodian restricts sending and has not signed for the model `to` they go to, and
    `ContractError` where a folder holds too much to look through."""
    from manuscript_guard.usable import named

    _held(project, to)
    analysis, figures = project.path("analysis"), project.path("figures")
    root, real = _real(project.root), _real(analysis)
    if not real.is_relative_to(root):
        raise NotGiven(f"the analysis folder leads to {real}, out of the paper's own")
    within, found = [real], {}
    if _real(figures).is_relative_to(root):
        within.append(_real(figures))
    else:
        # Not by its path, which may be a whole one and name whose computer this is.
        found[figures] = Script("figures", figures, FOLDER_ELSEWHERE)
    # One folder may stand in the other, or be the other.
    for base in (analysis, figures)[: len(within)]:
        for path in _walked(base):
            found.setdefault(_real(path.parent) / path.name,
                             Script(named(project, path), path, _left_out(path, within)))
    return sorted(found.values(), key=lambda one: one.name)


def _walked(base: Path) -> Iterator[Path]:
    """Each file under `base` that ends as a script does."""
    from manuscript_guard.gates.software import LIBRARIES

    real, seen = _real(base), 0
    for here, folders, files in os.walk(base):
        folders[:] = sorted(name for name in folders
                            if not name.startswith(".") and name not in LIBRARIES
                            and _real(Path(here, name)).is_relative_to(real))  # fmt: skip
        seen += len(folders) + len(files)
        if seen > MOST:
            raise ContractError(f"{base} holds more than {MOST:,} files and folders, which is too "
                                "much to look through for the scripts")  # fmt: skip
        for file in sorted(files):
            path = Path(here, file)
            if not file.startswith(".") and _is_script(path):
                yield path


def _real(path: Path) -> Path:
    return Path(os.path.realpath(path))


def _is_script(path: Path) -> bool:
    return path.suffix.lower() in SCRIPTS or path.suffix.lower() == NOTEBOOK


def _left_out(path: Path, within: list[Path]) -> str | None:
    """Why the script at `path` is not given, or None. `within` are the folders it may lead to."""
    from manuscript_guard.gates.software import LIBRARIES

    leads = _real(path)
    inside = [leads.relative_to(one).parts for one in within if leads.is_relative_to(one)]
    if not inside:
        return ELSEWHERE
    # One folder may be a part the other does not enter, and be named all the same.
    if not _is_script(leads) or leads.suffix.lower() != path.suffix.lower() or all(
            any(part.startswith(".") or part in LIBRARIES for part in parts)
            for parts in inside):  # fmt: skip
        return NOT_A_SCRIPT
    try:
        if not leads.is_file():  # A pipe, or a device, has no end.
            return UNREADABLE
        size = leads.stat().st_size
    except OSError:
        return UNREADABLE
    most = LARGEST_NOTEBOOK if path.suffix.lower() == NOTEBOOK else LARGEST
    return LARGE if size > most else None


def listing(project: Project, to: str | None = None) -> dict[str, Any]:
    """The scripts an agent may ask for, by name, and those it may not."""
    found = scripts(project, to)
    return {
        "scripts": [one.name for one in found if one.why is None],
        "left_out": [{"file": one.name, "why": one.why} for one in found if one.why],
    }


def given(project: Project, name: str, to: str | None = None) -> dict[str, Any]:
    """The script called `name` as an agent is given it, how many keys were taken out of it, and
    how many of its letters could not be read. `NotGiven` where it is none of theirs, or is left
    out."""
    from manuscript_guard.agent_tools.passwords import without_passwords
    from manuscript_guard.sent.keys import WITHHELD, is_code, withheld

    one = next((one for one in scripts(project, to) if one.name == name), None)
    if one is None:
        raise NotGiven(
            f"{name} is no script of the paper's analysis or figures; `read code` lists them"
        )
    if one.why:
        raise NotGiven(f"{name} is left out: {one.why}")
    text, unread = _text(one)
    shown = without_passwords(withheld(text, code=is_code(name)))
    return {"file": name, "text": shown,
            "keys_withheld": shown.count(WITHHELD) - text.count(WITHHELD),
            "letters_unread": unread}  # fmt: skip


def _text(one: Script) -> tuple[str, int]:
    """The code of a script as text, with how many of its letters could not be read, or
    `NotGiven` where it is none. A script saved in the letters of one language, as an old one on
    Windows is, is read but for those: which language it was is not in the file."""
    try:
        data = one.path.read_bytes()
    except OSError:
        raise NotGiven(f"{one.name} is left out: {UNREADABLE}") from None
    if b"\0" in data:  # A table saved under a script's name, or text in two bytes a letter.
        raise NotGiven(f"{one.name} is left out: {UNREADABLE}")
    text = data.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    if one.path.suffix.lower() == NOTEBOOK:
        text = _cells(one.name, text)
    if len(text) > LARGEST:
        raise NotGiven(f"{one.name} is left out: {LARGE}")
    return text, max(text.count(_UNREAD) - data.count(_UNREAD.encode()), 0)


def _cells(name: str, text: str) -> str:
    """The code and the notes of a notebook, each cell under a line that says which it is."""
    try:
        document = json.loads(text)
    except (ValueError, RecursionError, MemoryError):
        raise NotGiven(f"{name} is left out: {UNREADABLE}") from None
    cells = document.get("cells") if isinstance(document, dict) else None
    if not isinstance(cells, list):
        raise NotGiven(f"{name} is left out: {OLD}")
    out = []
    for cell in cells:
        kind = cell.get("cell_type") if isinstance(cell, dict) else None
        if kind == "code":
            out.append("# %%\n" + _source(cell))
        elif kind == "markdown":
            note = _WRITTEN_IN.sub("[left out]", _source(cell))
            out.append("# %% [markdown]\n" + note)
    return "\n\n".join(out)


def _source(cell: dict[str, Any]) -> str:
    written = cell.get("source")
    if isinstance(written, list):
        return "".join(part for part in written if isinstance(part, str))
    return written if isinstance(written, str) else ""


__all__ = ["NotGiven", "Script", "given", "listing", "restricted", "scripts"]
