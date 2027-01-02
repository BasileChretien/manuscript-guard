"""`submit --made`: which pack stands in `build/submission`, and if it is of the paper as it is.

`submit` says what is in the pack as it makes it. Later nothing did: whether the folder holds one,
or a part of one that was stopped half way; whether it passed the checks; which of its files were
changed or taken away since; and whether the paper is still the one it is of, which `check` says
only where it is not. A program that shows the pack could go by its own last run alone, and called
"done" one that had since been deleted, or made again in a terminal without its checks (2027-01-01).

It reads the folder and its MANIFEST.yaml, which `submit` takes away first and writes last, so that
files without one are a part of a pack. It makes nothing and decides nothing: what has changed since
is what G1 finds (`gates/pack.py`), and its schema is `contracts/schemas/submit-made.schema.json`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.project import Project
from manuscript_guard.digests import sha256_of
from manuscript_guard.findings import Report
from manuscript_guard.policy import SUBMISSION, apply_stage
from manuscript_guard.submit_told import KINDS
from manuscript_guard.submit_told import MANIFEST as OF_THE_LIST

SCHEMA = "manuscript-guard/submit-made/1"
#: What stands in the folder: nothing; files and no list of them, as a `submit` leaves that was
#: stopped while it filled the folder; a list that does not read as one; or a pack.
NONE, PART, UNREAD, MADE = "none", "part", "unread", "made"
STATES = (NONE, PART, UNREAD, MADE)
#: Of the paper as it is, of an earlier version of it, or not known.
CURRENT, EARLIER, UNKNOWN = "current", "earlier", "unknown"
VERSIONS = (CURRENT, EARLIER, UNKNOWN)
#: A file of the pack since it was made. One that another program holds open may not be readable.
AS_MADE, CHANGED, MISSING, UNREADABLE = "as-made", "changed", "missing", "unreadable"
SINCE = (AS_MADE, CHANGED, MISSING, UNREADABLE)

#: The options of `submit` that say how a pack is to be made.
_TO_MAKE_ONE = ("offline", "csl", "document", "latex", "skip_checks", "highlight")


@dataclass(frozen=True)
class File:
    """One file the list names: its name there, what it is where the list says, and whether it
    is still the file that was packed."""

    name: str
    kind: str | None
    since: str


@dataclass(frozen=True)
class Stands:
    """What stands in the folder. `files` are those the list names, and `unlisted` the others."""

    folder: Path
    state: str
    held: dict[str, Any] = field(default_factory=dict)
    files: tuple[File, ...] = ()
    unlisted: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    untold: tuple[str, ...] = ()
    this_submission: bool = True
    again: tuple[str, dict[str, Any] | None] = ("", None)
    report: Report = field(default_factory=Report)

    @property
    def version(self) -> str:
        return EARLIER if self.changed else UNKNOWN if self.untold else CURRENT

    @property
    def checked(self) -> bool | None:
        """Whether its checks passed as it was made; None where the list does not say."""
        said = str(self.held.get("checks") or "")
        return True if said == "passed" else False if said.startswith("SKIPPED") else None

    @property
    def journal(self) -> str | None:
        from manuscript_guard.gates.pack import NO_JOURNAL

        said = self.held.get("journal")
        return None if said in (None, NO_JOURNAL) else str(said)


def look(project: Project) -> Stands:
    """What stands in the pack's folder, held to the paper as it is. It writes nothing."""
    from manuscript_guard.gates.pack import (
        MANIFEST,
        for_this_submission,
        held_to,
        made_again,
        said_stale,
    )

    folder = project.path("build") / "submission"
    there = _there(folder)
    if not there:
        return Stands(folder, NONE)
    if MANIFEST not in there:
        return Stands(folder, PART, unlisted=tuple(there))
    held = _read(folder / MANIFEST)
    files = None if held is None else _files(folder, held)
    if held is None or files is None:
        return Stands(folder, UNREAD, unlisted=tuple(one for one in there if one != MANIFEST))
    listed = {MANIFEST, *(one.name for one in files)}
    now = held_to(project, held)
    said = said_stale(project, held, now.changed, SUBMISSION).merge(_of_the_document(project))
    return Stands(
        folder, MADE, held, files, tuple(one for one in there if one not in listed),
        tuple(map(str, now.changed)), tuple(map(str, now.untold)),
        for_this_submission(project, held),
        made_again(project, held, now.changed),
        apply_stage(said, SUBMISSION)[0],
    )  # fmt: skip


def _there(folder: Path) -> list[str]:
    """Each file of the folder by its name in it, but for what Word and the system keep there."""
    from manuscript_guard.audit import is_lock_file
    from manuscript_guard.deposit.plan import JUNK_FILES

    if not folder.is_dir():
        return []
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*")
                  if path.is_file() and not is_lock_file(path)
                  and path.name not in JUNK_FILES)  # fmt: skip


def _read(manifest: Path) -> dict[str, Any] | None:
    try:
        held = read_structured(manifest)
    except (ContractError, OSError, UnicodeDecodeError):
        return None
    return held if isinstance(held, dict) else None


def _files(folder: Path, held: dict[str, Any]) -> tuple[File, ...] | None:
    """Each file the list names, or None where it is not the list `submit` writes: it names none,
    gives one no checksum, or names one outside the folder, which is not looked for."""
    entries = held.get("files")
    if not isinstance(entries, list) or not entries:
        return None
    files = []
    for entry in entries:
        name, digest = (entry.get("file"), entry.get("sha256")) if isinstance(entry, dict) else (
            None, None)  # fmt: skip
        if not isinstance(name, str) or not isinstance(digest, str):
            return None
        if not _inside(folder, name):
            return None
        kind = entry.get("kind")
        files.append(File(name, kind if kind in KINDS else None, _since(folder / name, digest)))
    return tuple(files)


def _inside(folder: Path, name: str) -> bool:
    if "\0" in name:  # no file has it, and Python 3.13 on Windows resolves it all the same
        return False
    try:
        return (folder / name).resolve().is_relative_to(folder.resolve())
    except (OSError, ValueError):  # a name no file can have
        return False


def _since(path: Path, digest: str) -> str:
    try:
        if not path.is_file():
            return MISSING
        return AS_MADE if sha256_of(path) == digest else CHANGED
    except OSError:
        return UNREADABLE


def _of_the_document(project: Project) -> Report:
    """What G4 finds of this pack's main document, and nothing of one it only foresees."""
    from manuscript_guard.gates.main_document import check_main_document, last_pack

    return Report() if last_pack(project) is None else check_main_document(project, SUBMISSION)


def document(stands: Stands) -> dict[str, Any]:
    """What `submit --made --json` prints."""
    from manuscript_guard import __version__

    return {
        "schema": SCHEMA,
        "tool_version": __version__,
        "folder": os.path.abspath(stands.folder),
        "state": stands.state,
        "pack": _pack(stands) if stands.state == MADE else None,
        "unlisted": list(stands.unlisted),
        "findings": json.loads(stands.report.to_json(stage=SUBMISSION))["findings"],
    }


def _pack(stands: Stands) -> dict[str, Any]:
    from manuscript_guard.gates.pack import MANIFEST

    made_on = stands.held.get("assembled_on")
    says, values = stands.again
    listed = [*stands.files, File(MANIFEST, OF_THE_LIST, AS_MADE)]
    return {
        "made_on": None if made_on is None else str(made_on),
        "checked": stands.checked,
        "journal": stands.journal,
        "this_submission": stands.this_submission,
        "version": stands.version,
        "changed": list(stands.changed),
        "not_compared": list(stands.untold),
        "files": [{"name": one.name, "path": os.path.abspath(stands.folder / one.name),
                   "kind": one.kind, "since": one.since} for one in listed],
        "again": {"says": str(says), "values": values},
    }  # fmt: skip


def as_json(stands: Stands) -> str:
    """In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(document(stands), indent=2, ensure_ascii=True)


def sentences(stands: Stands, root: Path) -> list[str]:
    """The same for a person."""
    folder = _shown(stands.folder, root)
    if stands.state == NONE:
        return ["There is no submission pack: `manuscript-guard submit` makes one."]
    if stands.state == PART:
        return [f"{folder} holds {len(stands.unlisted)} file(s) and no list of them: a pack that "
                "was not finished. Send nothing from it; `manuscript-guard submit` makes the pack "
                "again."]  # fmt: skip
    if stands.state == UNREAD:
        return [f"{folder} holds a list of its files that cannot be read as the one `submit` "
                "writes, so nothing says what the pack is of."]  # fmt: skip
    made = f"{folder} holds the pack made on {stands.held.get('assembled_on') or 'a day not said'}"
    lines = [f"{made}, {_for(stands)}.", _of(stands)]
    if stands.checked is not True:
        lines.append("It was made with --skip-checks while checks were failing: it is not one to "
                     "send." if stands.checked is False else
                     "It does not say whether its checks passed.")  # fmt: skip
    lines += [f"  {one.name}{_SINCE_SAYS[one.since]}" for one in stands.files]
    lines += [f"  {name} (not put there by `submit`)" for name in stands.unlisted]
    return lines if stands.version == CURRENT else [*lines, f"{stands.again[0]}."]


_SINCE_SAYS = {AS_MADE: "", CHANGED: " (changed since the pack was made)",
               MISSING: " (gone)",
               UNREADABLE: " (cannot be read now: another program may have it open)"}  # fmt: skip


def _for(stands: Stands) -> str:
    to = "for no journal" if stands.journal is None else f"for {stands.journal}"
    return to if stands.this_submission else f"{to}, for a submission before this one"


def _of(stands: Stands) -> str:
    if stands.version == CURRENT:
        return "Nothing of the paper has changed since."
    if stands.version == EARLIER:
        return ("It is of an earlier version of the paper: what has changed since is "
                f"{', '.join(stands.changed)}.")  # fmt: skip
    return ("Nothing says whether the paper has changed since, in "
            f"{', '.join(stands.untold)}.")  # fmt: skip


def _shown(folder: Path, root: Path) -> str:
    return (folder.relative_to(root).as_posix() if folder.is_relative_to(root)
            else folder.as_posix())  # fmt: skip


def command(args: argparse.Namespace) -> int:
    """`submit --made`: exits 0 whatever stands there, and 2 with an option that makes a pack."""
    given = [name for name in _TO_MAKE_ONE if getattr(args, name, None)]
    if given:
        options = ", ".join(f"--{name.replace('_', '-')}" for name in given)
        print("manuscript-guard: `submit --made` says which pack is there and makes none: it goes "
              f"without {options}", file=sys.stderr)  # fmt: skip
        return 2
    project, _report = load_project(args.path)
    stands = look(project)
    print(as_json(stands) if args.json else "\n".join(sentences(stands, project.root)))
    return 0


__all__ = ["SCHEMA", "SINCE", "STATES", "VERSIONS", "Stands", "as_json", "command", "document",
           "look", "sentences"]  # fmt: skip
